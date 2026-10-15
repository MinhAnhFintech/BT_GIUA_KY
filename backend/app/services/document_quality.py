"""Validate before publication; compare sources without treating VCI as OCR ground truth."""
from copy import deepcopy
from typing import Any, Callable

from pydantic import ValidationError

from app.schemas.document import FinancialExtraction
from app.services.financial_templates import KEY_LINES


def assess(data: dict[str, Any] | None) -> dict[str, Any]:
    reasons = []
    try:
        parsed = FinancialExtraction.model_validate(data)
    except (ValidationError, TypeError):
        return {"basic_pass": False, "needs_review": True, "unit_confirmed": False,
                "reasons": ["Kết quả chưa đủ cấu trúc dữ liệu; cần phân tích lại"]}
    inc = parsed.income_statement
    if inc is None or not inc.lines:
        return {"basic_pass": False, "needs_review": True, "unit_confirmed": False,
                "reasons": ["Chưa đọc được bảng Kết quả kinh doanh"]}
    present = {l.key for l in inc.lines if l.current is not None}
    missing = set(KEY_LINES.get(inc.template, ())) - present
    if inc.template not in KEY_LINES:
        reasons.append("Chưa xác định mẫu báo cáo")
    if missing:
        reasons.append("Chưa đọc đủ chỉ tiêu chính")
    # Older miners only set a non-one multiplier when they actually detect a unit.
    known_unit = inc.unit_confirmed is True or (inc.unit_confirmed is None and inc.unit_multiplier > 1)
    suspicious_scale = any(r.reference and r.pdf and
                           (0.0000005 < abs(r.pdf / r.reference) < 0.000002 or
                            500000 < abs(r.pdf / r.reference) < 2000000)
                           for r in inc.reconciliation if not r.key.startswith("eps"))
    if suspicious_scale:
        known_unit = False
        reasons.append("Có dấu hiệu sai hệ số quy đổi tiền tệ; cần đối chiếu PDF")
    if not known_unit:
        reasons.append("Chưa xác minh được đơn vị tiền tệ của bảng")
    if not inc.checks:
        reasons.append("Chưa đủ dữ liệu kiểm tra số học")
    elif any(not c.ok for c in inc.checks):
        reasons.append("Có phép kiểm tra số học chưa khớp")
    basic = not reasons
    if any(not r.match for r in inc.reconciliation):
        reasons.append(f"Có chênh lệch với {data.get('reference_source') or 'nguồn tham chiếu'}; cần kiểm tra kỳ, phiên bản và số trong PDF")
    return {"basic_pass": basic, "needs_review": bool(reasons), "unit_confirmed": known_unit, "reasons": reasons}


def version_tuple(value: Any) -> tuple[int, ...]:
    """"1.10" > "1.9": so phiên bản theo số, không theo chuỗi. Không đọc được -> () (cũ nhất)."""
    try:
        return tuple(int(x) for x in value.split("."))
    except (ValueError, AttributeError):
        return ()


def usable(data: dict | None) -> bool:
    try:
        p = FinancialExtraction.model_validate(data)
        return bool(p.income_statement and any(l.current is not None for l in p.income_statement.lines))
    except (ValidationError, TypeError):
        return False


def prefer_candidate(previous: dict | None, candidate: dict) -> bool:
    """Never replace a readable result with an empty one or downgrade a verified source."""
    if not usable(candidate) or not assess(candidate)["unit_confirmed"]:
        return False
    if not usable(previous):
        return True
    if previous.get("verification"):
        return False  # preserve manually checked provenance; a human can explicitly replace later
    if version_tuple(candidate.get("miner_version")) < version_tuple(previous.get("miner_version")):
        return False
    old, new = assess(previous), assess(candidate)
    def metrics(data, q):
        inc = data["income_statement"]
        return (q["basic_pass"], q["unit_confirmed"],
                -sum(not c["ok"] for c in inc.get("checks", [])),
                sum(l.get("current") is not None for l in inc["lines"]),
                -sum(not r["match"] for r in inc.get("reconciliation", [])))
    if old["basic_pass"]:
        old_keys = {l["key"] for l in previous["income_statement"]["lines"] if l.get("current") is not None}
        new_keys = {l["key"] for l in candidate["income_statement"]["lines"] if l.get("current") is not None}
        if not new["basic_pass"] or not old_keys <= new_keys:
            return False
        if sum(not r["match"] for r in candidate["income_statement"].get("reconciliation", [])) > sum(not r["match"] for r in previous["income_statement"].get("reconciliation", [])):
            return False
    return metrics(candidate, new) > metrics(previous, old)


def is_trusted(result: dict) -> bool:
    """Basic PDF checks; disagreement with another version does not erase the source table."""
    inc = result.get("income_statement") or {}
    return bool(result["quality"]["basic_pass"]) and bool(inc.get("lines"))


Fallback = Callable[[str, str | None], dict[str, Any] | None]
MAX_EPS_VND = 1_000_000  # EPS cao nhất thị trường cỡ vài chục nghìn đồng; vượt 1 triệu chắc chắn là số đọc nhầm dòng


def salvage(data: dict) -> tuple[dict, bool]:
    """Kết quả cũ sai cấu trúc: giữ phần ý kiến kiểm toán còn hợp lệ, bỏ bảng KQKD hỏng (lấy số từ nguồn khác).

    Trả (dữ liệu hợp lệ theo FinancialExtraction, có phải sửa hay không)."""
    from app.schemas.document import AuditResult

    try:
        FinancialExtraction.model_validate(data)
        return data, False
    except (ValidationError, TypeError):
        pass
    try:
        audit = AuditResult.model_validate(data.get("audit")).model_dump()
    except (ValidationError, TypeError, AttributeError):
        audit = {"opinion": "UNKNOWN", "opinion_label": "Không xác định", "auditor": None, "excerpt": None,
                 "emphasis_of_matter": None, "pages": []}
    ocr_pages = data.get("ocr_pages") if isinstance(data.get("ocr_pages"), list) else []
    return {
        "miner_version": data.get("miner_version"), "page_count": int(data.get("page_count") or 0),
        "ocr_pages": [p for p in ocr_pages if isinstance(p, int)], "audit": audit, "income_statement": None,
        "warnings": [w for w in data.get("warnings", []) if isinstance(w, str) and "kiểm toán" in w],
    }, True


def _pdf_note(result: dict) -> str:
    inc = result["income_statement"]
    pages = f"{inc['page']}–{inc['last_page']}" if inc.get("last_page") else str(inc["page"])
    how = "đọc bằng OCR từ bản scan" if inc["page"] in (result.get("ocr_pages") or []) else "đọc từ lớp chữ của PDF"
    checks, recon = inc.get("checks", []), inc.get("reconciliation", [])
    note = (f"Nguồn số liệu: PDF BCTC gốc (CafeF), trang {pages}, {how}; "
            f"{sum(c['ok'] for c in checks)}/{len(checks)} phép kiểm tra số học đúng")
    if recon:
        note += f", khớp {result.get('reference_source') or 'nguồn tham chiếu'} {sum(r['match'] for r in recon)}/{len(recon)} chỉ tiêu"
    return note + "."


def for_response(data: dict, fallback: Fallback | None = None, *, consolidated: bool | None = None,
                 quarter: int | None = None, assurance: str | None = None) -> dict:
    """Read-only view: preserve readable PDF rows and their warnings; keep source scopes separate.

    - figures_source = PDF: số đọc từ PDF đã xác định đơn vị; quality/warnings indicate completeness and validation;
    - figures_source = VCI / KBS: số từ nguồn có cấu trúc cho đúng kỳ, phạm vi của tài liệu
      (fallback(period_basis, template) -> statement_sources.figures_for);
    - figures_source = UNVERIFIED: không có nguồn tin cậy, ẩn số tiền.
    figures_note luôn ghi rõ số đang hiển thị lấy từ đâu. Số OCR gốc vẫn nằm nguyên trong DB (GET không ghi DB)."""
    # Salvaging an invalid table must not lose the known period of its columns.
    original_basis = ((data.get("income_statement") or {}).get("period_basis") or data.get("period_basis") or "UNKNOWN")
    data, repaired = salvage(data)
    data = deepcopy(data)
    raw_income = data.get("income_statement")
    # Older records may retain an incorrect consolidated comparison for a parent-company PDF.
    ambiguous_period = (quarter == 2 and assurance == "REVIEWED" and
                        ((raw_income or {}).get("period_basis") or original_basis) == "UNKNOWN")
    if isinstance(raw_income, dict) and (consolidated is False or ambiguous_period):
        raw_income["reconciliation"] = []
    result = _recompute(data)
    if repaired:
        result["quality"]["reasons"] = ["Kết quả bóc tách cũ sai cấu trúc (thiếu đơn vị / thông tin bảng)"]
    inc = result.get("income_statement")
    alt_cache: list = []

    def resolve_period(template: str | None) -> dict[str, Any] | None:
        """BCTC quý 2 soát xét không rõ cột là quý 2 hay lũy kế 6 tháng: thử cả hai nguồn, nhận kỳ mà số PDF khớp
        (>= 80% chỉ tiêu so được, tối thiểu 3). Không khớp rõ ràng với kỳ nào -> không đoán."""
        from app.services.financial_report_miner import compare_with_reference
        lines = inc.get("lines", []) if isinstance(inc, dict) else []
        best = None
        for basis in ("QUARTER", "CUMULATIVE"):
            alt = fallback(basis, template)
            if not alt or not lines:
                continue
            reference = {l["key"]: l["current"] for l in alt["income_statement"]["lines"] if l.get("current") is not None}
            rows = compare_with_reference(lines, reference, template)
            matched = sum(r["match"] for r in rows)
            if len(rows) >= 3 and matched >= 0.8 * len(rows) and (best is None or matched > best[0]):
                best = (matched, basis, alt)
        if best is None:
            return None
        inc["period_basis"] = best[1]
        return best[2]

    def get_alt() -> dict[str, Any] | None:
        if not alt_cache:
            basis = (inc.get("period_basis") if isinstance(inc, dict) else None) or original_basis
            template = inc.get("template") if isinstance(inc, dict) else None
            if not fallback:
                alt_cache.append(None)
            elif ambiguous_period:
                alt_cache.append(resolve_period(template))
            else:
                alt_cache.append(fallback(basis, template))
        return alt_cache[0]

    readable_pdf = isinstance(inc, dict) and inc.get("lines") and inc.get("checks") and result["quality"]["unit_confirmed"]
    if readable_pdf:
        result["figures_source"] = "PDF"
        result["reference_source"] = "VCI" if inc.get("reconciliation") else None
        alt = get_alt()
        if alt:
            # Đối chiếu với nguồn có cấu trúc tốt nhất hiện có (KBS trước VCI), không dùng số VCI lưu lúc OCR: VCI
            # chưa cập nhật số quý gần nhất ở nhiều mã
            from app.services.financial_report_miner import compare_with_reference
            reference = {l["key"]: l["current"] for l in alt["income_statement"]["lines"] if l.get("current") is not None}
            inc["reconciliation"] = compare_with_reference(inc["lines"], reference, inc["template"])
            result["reference_source"] = alt["source"] if inc["reconciliation"] else None
            result["quality"] = assess(result)
            # Có nguồn cùng kỳ, cùng phạm vi mà bảng PDF lệch nguồn đó hoặc sai phép tính số học (OCR đọc sai chữ số,
            # mất nhóm số: vd MBB 3444 LNST cổ đông mẹ 778,9 tỷ thay vì 26.779 tỷ) -> không hiển thị số PDF sai, dùng
            # nguồn có cấu trúc. Bảng PDF chỉ thiếu dòng nhưng các dòng đọc được đều khớp thì vẫn giữ.
            # Khi KHÔNG có nguồn nào (BCTC công ty mẹ, kỳ quá cũ) bảng PDF vẫn hiển thị kèm cảnh báo.
            # Cột cùng kỳ của PDF cũng được đối chiếu với cột cùng kỳ của nguồn (OCR hay đọc sai cột phải)
            alt_previous = {l["key"]: l["previous"] for l in alt["income_statement"]["lines"] if l.get("previous") is not None}
            previous_rows = compare_with_reference(
                [{**l, "current": l.get("previous")} for l in inc["lines"] if l.get("previous") is not None],
                alt_previous, inc["template"])
            if (not all(r["match"] for r in inc["reconciliation"])
                    or not all(r["match"] for r in previous_rows)
                    or not all(c["ok"] for c in inc.get("checks", []))):
                readable_pdf = False
    # A newly available reference can reveal a million-fold unit error. Re-check
    # the publication gate after comparison, before returning any PDF amounts.
    if readable_pdf and result["quality"]["unit_confirmed"]:
        result["figures_note"] = _pdf_note(result)
        if result["quality"]["needs_review"]:
            result["figures_note"] += " Bảng PDF còn cần kiểm tra; các dòng chưa đọc được được ghi rõ bên dưới."
            result["warnings"] = list(dict.fromkeys(result.get("warnings", []) + result["quality"]["reasons"]))
        # Keep expected core indicators visible as missing, rather than silently dropping their rows.
        from app.services.financial_templates import TEMPLATES
        known = {l["key"] for l in inc["lines"]}
        for spec in TEMPLATES.get(inc.get("template"), []):
            if spec.key in inc.get("missing_key_lines", []) and spec.key not in known:
                inc["lines"].append({"key": spec.key, "code": spec.code, "label": spec.label,
                                     "source_label": "Chưa đọc được chỉ tiêu này từ PDF", "printed_code": None,
                                     "current": None, "previous": None})
        if not inc.get("reconciliation"):
            result["reference_note"] = (
                "Chưa xác định được cột là số quý hay lũy kế; chưa đối chiếu để tránh ghép sai kỳ." if ambiguous_period else
                "BCTC công ty mẹ: chưa có nguồn cùng kỳ, cùng phạm vi để đối chiếu; không dùng số hợp nhất thay thế." if consolidated is False else
                "Chưa có nguồn thứ hai cùng kỳ, cùng phạm vi để đối chiếu. Kiểm tra số học không thay thế đối chiếu nguồn."
            )
        return result

    reasons = "; ".join(result["quality"]["reasons"]) or "lệch với dữ liệu hệ thống"
    alt = get_alt()
    # Cảnh báo về bảng OCR không còn áp dụng cho số đang hiển thị; giữ cảnh báo về ý kiến kiểm toán
    audit_warnings = [w for w in result.get("warnings", []) if "kiểm toán" in w]
    if alt:
        result["income_statement"] = alt["income_statement"]
        result["figures_source"], result["reference_source"] = alt["source"], alt["reference_source"]
        result["figures_note"] = alt["note"]
        result["quality"] = assess(result)
        result["warnings"] = [f"Bảng KQKD đọc từ PDF chưa đạt kiểm tra ({reasons})."] + audit_warnings
        return result
    if isinstance(inc, dict):
        inc.update(lines=[], checks=[], reconciliation=[], missing_key_lines=[])
    result["figures_source"], result["reference_source"] = "UNVERIFIED", None
    result["figures_note"] = "Chưa có nguồn số liệu tin cậy cho đúng kỳ và phạm vi của báo cáo này."
    result["warnings"] = [f"Bảng KQKD đọc từ PDF chưa đạt kiểm tra ({reasons}); VCI và KBS không có số cùng kỳ, "
                          "cùng phạm vi để thay thế."] + audit_warnings
    return result


def _recompute(data: dict) -> dict:
    """Recompute old stored validation flags on a copy, never mutate DB on GET."""
    from app.services.financial_report_miner import check_identities, compare_with_reference
    result = deepcopy(data)
    inc = result.get("income_statement")
    if isinstance(inc, dict) and inc.get("template") in KEY_LINES:
        lines = inc.get("lines", [])
        for line in lines:
            # EPS (đồng/cổ phiếu) không thể lên tới hàng triệu: OCR đã ghép nhầm một số tiền vào dòng EPS
            # (ACB 356: EPS 301.752.241.467) -> bỏ giá trị, không hiển thị
            if line.get("key", "").startswith("eps"):
                for period in ("current", "previous"):
                    if line.get(period) is not None and abs(line[period]) > MAX_EPS_VND:
                        line[period] = None
        present = {l["key"] for l in lines if l.get("current") is not None}
        inc["missing_key_lines"] = [k for k in KEY_LINES[inc["template"]] if k not in present]
        reference = {r["key"]: r["reference"] for r in inc.get("reconciliation", [])}
        inc["reconciliation"] = compare_with_reference(lines, reference, inc["template"])
        # Preserve additional manually verified identities; refresh the standard ones.
        standard = check_identities(inc["template"], {l["key"]: l["current"] for l in lines if l.get("current") is not None},
                                    inc.get("unit_multiplier") or 1)
        formulas = {c["formula"] for c in standard}
        inc["checks"] = standard + [c for c in inc.get("checks", []) if c["formula"] not in formulas]
    result["quality"] = assess(result)
    return result
