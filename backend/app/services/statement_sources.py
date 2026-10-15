"""Nguồn số liệu KQKD thay thế khi số OCR từ PDF scan không đạt kiểm tra.

Thứ tự ưu tiên cho một tài liệu BCTC:
1. PDF gốc (CafeF) - có dòng đọc được, xác định đơn vị và có phép kiểm tra; giữ cảnh báo thiếu/chênh lệch;
2. KBS (KB Securities) - gọi trực tiếp API SAS của KBS qua vnstock, khi có đúng kỳ và phạm vi (hợp nhất / mẹ);
3. VCI (Vietcap) - số đã chuẩn hoá, lưu trong financial_ratios.raw_data (số HỢP NHẤT, đơn vị đồng); dùng để đối
   chiếu KBS và thay thế khi KBS không có số (BCTC lũy kế 6/9 tháng, kỳ cũ, KBS lỗi mạng).

Lưu ý về KBS (kiểm tra 15/10/2026, vnstock 4.0.9):
- Bảng DataFrame vnstock dựng từ KBS bị đảo nhãn kỳ (cột "2025" chứa số 2022) -> tự đọc phản hồi thô (Head/Content).
- API quý trả Head có ID và nhãn kỳ trùng lặp (vd ba cột cùng "2025 Q4"), giá trị từ cột thứ ba không khớp nhãn ->
  chỉ nhận khối cột đầu có ID tăng liên tục (thường 2 quý gần nhất); số năm không bị lỗi này.
- Giá trị tiền tính theo nghìn đồng (tham số unit=1000), EPS tính theo đồng.
"""

import logging
import re
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialRatio
from app.services.financial_report_miner import check_identities, compare_with_reference, unaccent
from app.services.financial_templates import KEY_LINES, TEMPLATE_NAMES, TEMPLATES, detect_template, match_line

logger = logging.getLogger(__name__)

SOURCE_NAMES = {
    "PDF": "PDF BCTC gốc (CafeF)",
    "VCI": "VCI (Vietcap)",
    "KBS": "KBS (KB Securities)",
}
KBS_SCOPES = {"HN": "hợp nhất", "ĐL": "đơn lẻ", "CTM": "công ty mẹ"}
_CACHE_TTL = 6 * 3600
_ERROR_TTL = 600
_kbs_cache: dict[tuple[str, int], tuple[float, list[dict[str, Any]] | None]] = {}


# ====================================================================== KBS


def _clean_label(name: str) -> str:
    """'XI. Tổng lợi nhuận trước thuế (IX-X)' -> 'tong loi nhuan truoc thue'."""
    plain = unaccent(name).strip()
    plain = re.sub(r"^\s*(?:[0-9]+|[ivxlc]+)\s*[.)]\s*", "", plain)
    plain = re.sub(r"\((?:[ivxlc0-9+\-\s]+|bctc|vn[dð]|\*)\)", " ", plain)
    return re.sub(r"\s+", " ", plain).strip()


def _fetch_kbs_raw(ticker: str, term: int) -> dict[str, Any]:
    from vnstock.explorer.kbs.financial import Finance

    finance = Finance(symbol=ticker, period="year" if term == 1 else "quarter")
    return finance._fetch_financial_data("KQKD", term, page=1, page_size=8)


def parse_kbs(response: dict[str, Any], template: str) -> list[dict[str, Any]]:
    """Các kỳ đọc được: [{year, quarter (0 = năm), scope, audited, values: {khóa: đồng}}], mới nhất trước."""
    heads = [h for h in response.get("Head") or [] if isinstance(h, dict)]
    content = response.get("Content") or {}
    rows = next((v for k, v in content.items() if "kinh doanh" in unaccent(k)), None) or next(iter(content.values()), [])
    periods: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    last_id = 0
    for position, head in enumerate(heads, 1):
        term = str(head.get("TermCode") or "")
        quarter = int(term[1]) if re.fullmatch(r"Q[1-4]", term) else 0
        label = (int(head.get("YearPeriod") or 0), quarter)
        head_id = int(head.get("ID") or 0)
        # Chỉ nhận khối cột đầu có ID tăng liên tục; ID quay lại / nhãn trùng = khối mới mà giá trị không khớp nhãn
        # (VHM, LPB: cột thứ 3 ghi "2025 Q4" nhưng chứa số quý 3/2025)
        if label in seen or not label[0] or head_id <= last_id:
            break
        seen.add(label)
        last_id = head_id
        periods.append({"year": label[0], "quarter": quarter, "scope": head.get("United"),
                        "audited": head.get("AuditedStatus"), "position": position, "values": {}})
    for row in rows:
        name = row.get("Name") or ""
        spec = match_line(template, _clean_label(name))
        if spec is None:
            continue
        for period in periods:
            raw = row.get(f"Value{period['position']}")
            if raw is None or spec.key in period["values"]:
                continue
            value = float(raw) if spec.per_share else float(raw) * 1000
            if spec.per_share and abs(value) <= 1:
                continue  # KBS ghi EPS pha loãng = 1 khi không có số
            period["values"][spec.key] = value
    for period in periods:
        # KBS không điền EPS pha loãng: cột này chứa giá trị rác 1-10 đồng (FPT 2, MWG 5, VHM 10) trong khi EPS cơ bản
        # hàng nghìn đồng -> bỏ khi lệch quá xa EPS cơ bản (EPS pha loãng luôn xấp xỉ EPS cơ bản)
        values = period["values"]
        diluted, basic = values.get("eps_diluted_vnd"), values.get("eps_basic_vnd")
        if diluted is not None and (abs(diluted) < 10 or (basic and abs(diluted) < 0.5 * abs(basic))):
            values.pop("eps_diluted_vnd")
    return [p for p in periods if p["values"]]


def kbs_periods(ticker: str, template: str, term: int) -> list[dict[str, Any]] | None:
    """term: 1 = năm, 2 = quý. Có cache trong process; lỗi mạng -> None (không chặn API)."""
    key = (f"{ticker}:{template}", term)
    cached = _kbs_cache.get(key)
    if cached and time.monotonic() - cached[0] < (_CACHE_TTL if cached[1] is not None else _ERROR_TTL):
        return cached[1]
    try:
        value = parse_kbs(_fetch_kbs_raw(ticker, term), template)
    except Exception as exc:  # nguồn phụ: lỗi không được làm hỏng phản hồi
        logger.warning("KBS %s (term=%d) lỗi: %s", ticker, term, exc)
        value = None
    _kbs_cache[key] = (time.monotonic(), value)
    return value


# ====================================================================== VCI


VCI_REVERSED_SIGN = frozenset({
    # DN
    "sales_deductions", "cost_of_sales", "financial_expenses", "interest_expenses", "selling_expenses",
    "general_and_admin_expenses", "other_expenses",
    # NH
    "interest_and_similar_expenses", "fees_and_commission_expenses", "provision_for_credit_losses",
    # CK
    "expense_from_financial_activities", "operating_expense", "general_and_administrative_expenses",
    # thuế (mọi mẫu)
    "business_income_tax_current", "business_income_tax_deferred", "business_income_tax_expenses",
})


def vci_statement(db: Session, stock_id: int, year: int, quarter: int) -> dict[str, float] | None:
    row = db.scalars(select(FinancialRatio).where(
        FinancialRatio.stock_id == stock_id, FinancialRatio.year == year, FinancialRatio.quarter == quarter)).first()
    data = ((row.raw_data or {}).get("statements") or {}).get("income_statement") if row else None
    if not data:
        return None
    values = {k: float(v) for k, v in data.items() if isinstance(v, (int, float))}
    # VCI ghi mọi khoản chi phí / thuế với dấu ngược cách trình bày BCTC và KBS (kiểm tra năm 2025, 31 mã: 100% các
    # khoá dưới đây ngược dấu KBS, không mã nào cùng dấu) -> đổi dấu để hai nguồn cùng quy ước. Nhờ vậy cột cùng kỳ
    # lấy từ VCI ghép được với cột kỳ này lấy từ KBS, và một quy ước kiểm tra số học dùng cho cả hai nguồn.
    for key in VCI_REVERSED_SIGN:
        if key in values:
            values[key] = -values[key]
    # Ngân hàng: VCI ghi phần LNST của cổ đông không kiểm soát (minority_interest) như một khoản trừ (số âm);
    # BCTC và KBS ghi số dương (LNST = cổ đông mẹ + không kiểm soát) -> đổi dấu. Doanh nghiệp (minority_interests)
    # VCI đã ghi số dương (FPT, VHM, SAB, VNM, HPG năm 2025), giữ nguyên.
    if "minority_interest" in values:
        values["minority_interest"] = -values["minority_interest"]
    # Mẫu NH dùng khoá minority_interest, mẫu DN / BH dùng minority_interests: VCI chỉ ghi một trong hai
    for a, b in (("minority_interest", "minority_interests"), ("minority_interests", "minority_interest")):
        if a in values:
            values.setdefault(b, values[a])
    return values


def _sum(parts: list[dict[str, float] | None]) -> dict[str, float] | None:
    if not parts or any(p is None for p in parts):
        return None
    if len(parts) == 1:
        return dict(parts[0])  # annual / one quarter is not an aggregation; retain per-share values
    keys = set.intersection(*(set(p) for p in parts))
    return {k: sum(p[k] for p in parts) for k in keys if not k.startswith("eps")}


# ====================================================================== Chọn nguồn cho một tài liệu


def _period(doc, period_basis: str) -> tuple[list[int], str]:
    """Các quý cần cộng (0 = năm) và nhãn kỳ hiển thị."""
    q = doc.quarter or 0
    if q == 0:
        return [0], f"năm {doc.year}"
    if q == 6:
        return [1, 2], f"6 tháng đầu năm {doc.year}"
    if period_basis == "CUMULATIVE" and q > 1:
        return list(range(1, q + 1)), f"lũy kế {3 * q} tháng năm {doc.year}"
    return [q], f"quý {q}/{doc.year}"


def _lines(template: str, current: dict[str, float], previous: dict[str, float] | None, source: str) -> list[dict]:
    out = []
    for spec in TEMPLATES[template]:
        value = current.get(spec.key)
        if value is None or (spec.per_share and not value):
            continue
        prev = (previous or {}).get(spec.key)
        out.append({"key": spec.key, "code": spec.code, "label": spec.label, "source_label": SOURCE_NAMES[source],
                    "printed_code": None, "current": value, "previous": prev if prev or not spec.per_share else None,
                    "unit_confirmed": True, "source": source})
    return out


def figures_for(db: Session, stock, doc, period_basis: str, template: str | None) -> dict[str, Any] | None:
    """Bảng KQKD từ nguồn có cấu trúc cho đúng kỳ / phạm vi của tài liệu; None nếu không có nguồn phù hợp."""
    if not doc.year or (doc.quarter == 2 and getattr(doc, "assurance", None) == "REVIEWED" and period_basis == "UNKNOWN"):
        return None  # no quarterly/half-year guessing when the PDF column is unreadable
    template = template if template in TEMPLATES else detect_template(stock.company_type, "")
    quarters, period_label = _period(doc, period_basis)
    years = (doc.year, doc.year - 1)

    candidates: dict[str, tuple[dict[str, float], dict[str, float] | None, str]] = {}
    # VCI chỉ có số hợp nhất -> không dùng cho BCTC công ty mẹ
    if doc.consolidated is not False:
        cur = _sum([vci_statement(db, stock.id, years[0], q) for q in quarters])
        if cur:
            prev = _sum([vci_statement(db, stock.id, years[1], q) for q in quarters])
            candidates["VCI"] = (cur, prev, "")

    if len(quarters) == 1:  # KBS quý không cộng dồn được an toàn (chỉ có vài kỳ gần nhất)
        periods = kbs_periods(stock.ticker, template, 1 if quarters[0] == 0 else 2) or []
        by_period = {(p["year"], p["quarter"]): p for p in periods}
        hit = by_period.get((years[0], quarters[0]))
        valid_scope = ("HN",) if doc.consolidated is True else ("ĐL", "CTM") if doc.consolidated is False else ("HN", "ĐL", "CTM")
        scope_ok = hit and hit["scope"] in valid_scope
        if hit and scope_ok:
            prev = by_period.get((years[1], quarters[0]))
            if prev and prev["scope"] != hit["scope"]:
                prev = None
            candidates["KBS"] = (hit["values"], prev["values"] if prev else None,
                                 KBS_SCOPES.get(hit["scope"], hit["scope"] or ""))

    if not candidates:
        return None
    # KBS là nguồn chính khi có đúng kỳ / phạm vi: kiểm tra 16/10/2026, ở các BCTC quý 2/2026 mà hai nguồn lệch
    # (GVR - PDF có lớp chữ, VIC, SHB, BSR, AAA, GAS, VPL - số OCR), chữ số trong PDF khớp KBS, không khớp VCI.
    # VCI dùng để đối chiếu và thay thế khi KBS không có (BCTC lũy kế, kỳ cũ, KBS lỗi mạng).
    def balanced(source: str) -> bool:
        checks = check_identities(template, candidates[source][0])
        return bool(checks) and all(c["ok"] for c in checks)

    primary = "KBS" if "KBS" in candidates else "VCI"
    secondary = next((s for s in candidates if s != primary), None)
    if secondary and not balanced(primary) and balanced(secondary):
        primary, secondary = secondary, primary  # vd MCH 2025: dòng LNST của KBS ghi trùng số cổ đông mẹ
    current, previous, scope = candidates[primary]
    if previous is None and secondary and candidates[secondary][1]:
        previous = candidates[secondary][1]  # KBS quý chỉ có 2 kỳ gần nhất -> cùng kỳ năm trước lấy từ VCI
        scope += (", " if scope else "") + f"cột cùng kỳ từ {SOURCE_NAMES[secondary]}"
    lines = _lines(template, current, previous, primary)
    if not lines:
        return None
    reconciliation = compare_with_reference(lines, candidates[secondary][0], template) if secondary else []
    checks = check_identities(template, {l["key"]: l["current"] for l in lines})
    present = {l["key"] for l in lines}
    note = f"Nguồn số liệu: {SOURCE_NAMES[primary]}, {period_label}"
    if scope:
        note += f" ({scope})"
    if secondary:
        matched = sum(r["match"] for r in reconciliation)
        note += f"; đối chiếu {SOURCE_NAMES[secondary]}: khớp {matched}/{len(reconciliation)} chỉ tiêu"
        if reconciliation and matched < 0.8 * len(reconciliation):
            note += (" (hai nguồn lệch nhau; ở các báo cáo đã đối chiếu tay với PDF gốc, số KBS khớp PDF còn VCI chưa cập nhật"
                     if primary == "KBS" else " (hai nguồn lệch nhau; nên đối chiếu PDF gốc") + ")"
    note += ". Số OCR từ PDF scan chưa đạt kiểm tra nên không được dùng."
    return {
        "source": primary,
        "reference_source": secondary,
        "note": note,
        "period_label": period_label,
        "income_statement": {
            "template": template, "template_name": TEMPLATE_NAMES[template], "unit_multiplier": 1,
            "unit_confirmed": True, "period_basis": "CUMULATIVE" if len(quarters) > 1 else ("QUARTER" if quarters[0] else "UNKNOWN"),
            "columns": 2 if previous else 1, "page": 0, "standard_codes": False,
            "lines": lines, "missing_key_lines": [k for k in KEY_LINES[template] if k not in present],
            "checks": checks, "reconciliation": reconciliation,
        },
    }
