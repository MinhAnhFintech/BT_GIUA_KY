"""Bóc tách Báo cáo thường niên (PDF) tiếng Việt: Tầm nhìn/Sứ mệnh, Rủi ro, Kế hoạch doanh thu, Chủ đề.

Cách tiếp cận (không cần dịch vụ ngoài, chạy offline trên CPU):
1. PyMuPDF đọc lớp chữ kèm toạ độ từng dòng, chuẩn hoá Unicode NFC (một số trang lưu tiếng Việt dạng tổ hợp).
2. Loại "nhiễu bố cục": thanh điều hướng/tiêu đề lặp trên >15% số trang.
3. Mỗi phần dùng một chiến lược riêng vì báo cáo VN trình bày rất khác nhau giữa các năm:
   - Rủi ro: bảng 3 cột (Tên rủi ro | Nội dung | Biện pháp). Thứ tự chữ trong bảng bị xáo, nên ghép theo
     toạ độ: cột xác định từ dòng tiêu đề bảng, hàng xác định bởi đường kẻ ngang (fallback: vị trí tên rủi ro).
   - Kế hoạch: (a) bảng có dòng "Tổng" -> gán số theo cột Doanh thu / LNTT; (b) infographic -> số lớn nhất
     gần nhãn "Doanh thu"/"Lợi nhuận trước thuế". Kiểm tra chéo: tăng trưởng phải khớp (kế hoạch / năm trước).
   - Tầm nhìn: chấm điểm câu chứa "sứ mệnh / tầm nhìn / mong muốn trở thành", ưu tiên trang có tiêu đề tương ứng.
4. Tích hợp vn-annual-report-miner (app/vendor/arminer, MIT):
   - OCREngine phân loại từng trang (chữ gốc / scan / font hỏng) và OCR các trang scan bằng EasyOCR
     (hoặc Tesseract nếu có), sửa lỗi dấu tiếng Việt. Chữ OCR được đưa vào các bước trên như dòng chữ thường
     (không có toạ độ cột nên bảng rủi ro trên trang scan không ghép được - ghi cảnh báo).
   - GenericFuzzyMatcher + từ điển YAML đo mức độ đề cập các chủ đề AI, Chuyển đổi số, ESG, Fintech
     (số lần / 10.000 từ), kèm câu ngữ cảnh và số trang. Trang OCR dùng thêm khớp mờ Levenshtein.
"""

import hashlib
import logging
from bisect import bisect_right
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

NAV_LINE = re.compile(r"^\s*(?:[•»]|\d{2}\s*[—–-]\s)")
NUMBER = re.compile(r"^-?\d{1,3}(?:\.\d{3})+(?:,\d+)?$|^-?\d{1,4}(?:,\d+)?$")
PERCENT = re.compile(r"^-?\d{1,3}(?:,\d+)?\s?%$")
MINER_VERSION = "1.1"
VENDOR_DIR = Path(__file__).resolve().parents[1] / "vendor" / "arminer"


@dataclass
class Line:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float
    bold: bool

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Page:
    number: int  # 1-based
    width: float
    height: float
    lines: list[Line]
    rules: list[tuple[float, float, float]] = field(default_factory=list)  # (y, x0, x1) đường kẻ ngang

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)


# ====================================================================== Đọc PDF


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\xa0", " ")


def load_pages(
    pdf_path: str | Path, ocr_texts: dict[int, str] | None = None
) -> tuple[list[Page], list[str]]:
    """ocr_texts: {số trang 1-based: chữ OCR} cho các trang scan, dùng khi lớp chữ gốc gần như trống."""
    import pymupdf

    warnings: list[str] = []
    pages: list[Page] = []
    with pymupdf.open(str(pdf_path)) as doc:
        for index, page in enumerate(doc):
            lines: list[Line] = []
            for block in page.get_text("dict")["blocks"]:
                for raw in block.get("lines", []):
                    spans = raw["spans"]
                    text = nfc("".join(s["text"] for s in spans)).strip()
                    if not text:
                        continue
                    x0, y0, x1, y1 = raw["bbox"]
                    lines.append(
                        Line(index + 1, x0, y0, x1, y1, text, spans[0]["size"], bool(spans[0]["flags"] & 16))
                    )
            rules = []
            for drawing in page.get_drawings():
                rect = drawing["rect"]
                if rect.height < 3 and rect.width > page.rect.width * 0.15:
                    rules.append((rect.y0, rect.x0, rect.x1))
            pages.append(Page(index + 1, page.rect.width, page.rect.height, lines, rules))

    for page in pages:
        text = (ocr_texts or {}).get(page.number, "")
        if text and sum(len(l.text) for l in page.lines) < 50:
            # Chữ OCR không có toạ độ: mỗi dòng EasyOCR (chế độ paragraph) là một đoạn -> xếp cách xa nhau
            # để bước ghép đoạn (_paragraphs) không nối cả trang thành một khối
            page.lines = [
                Line(page.number, 0, i * 40.0, page.width, i * 40.0 + 12, nfc(t).strip(), 10.0, False)
                for i, t in enumerate(text.splitlines())
                if t.strip()
            ]
    scanned = [p.number for p in pages if sum(len(l.text) for l in p.lines) < 50]
    if scanned and len(scanned) > len(pages) * 0.5:
        warnings.append(f"{len(scanned)}/{len(pages)} trang không đọc được chữ kể cả sau OCR")
    _strip_layout_noise(pages)
    return pages, warnings


def _strip_layout_noise(pages: list[Page]) -> None:
    """Bỏ dòng lặp lại ở nhiều trang (menu, tên báo cáo, khẩu hiệu) và dòng mục lục dạng '• ...', '01 — ...'."""
    counts = Counter(text for p in pages for text in {l.text for l in p.lines})
    threshold = max(3, len(pages) * 0.15)
    for page in pages:
        page.lines = [
            l for l in page.lines
            if counts[l.text] <= threshold and not (NAV_LINE.match(l.text) and len(l.text) < 80 and l.x0 < page.width * 0.2)
        ]


# ====================================================================== Rủi ro


def _same_row(a: Line, b: Line, tol: float = 6) -> bool:
    return abs(a.y0 - b.y0) <= tol


HEADER_WORDS = {"tên rủi ro", "loại rủi ro", "rủi ro", "nội dung", "mô tả", "biện pháp quản trị", "biện pháp"}


@dataclass
class RiskTable:
    top: float  # y của dòng tiêu đề (0 nếu bảng tiếp nối từ trang trước)
    name_x: float  # -1 nếu không có tiêu đề "Tên rủi ro"
    content_x: float
    measure_x: float
    right: float  # mép phải (bảng kế bên bắt đầu từ đây)
    bottom: float = 1e9  # mép dưới (bảng xếp chồng bên dưới bắt đầu từ đây)


def _find_risk_tables(page: Page) -> list[RiskTable]:
    """Mỗi cặp tiêu đề 'Nội dung' + 'Biện pháp' cùng hàng là một bảng; 1 trang có thể có 2 bảng cạnh nhau."""
    contents = [l for l in page.lines if l.text.lower() in ("nội dung", "mô tả", "mô tả rủi ro", "nội dung rủi ro")]
    measures = [l for l in page.lines if l.text.lower().startswith(("biện pháp", "giải pháp"))]
    names = [l for l in page.lines if l.text.lower() in ("tên rủi ro", "loại rủi ro")]
    found: list[tuple[Line, Line]] = []
    for c in sorted(contents, key=lambda l: l.x0):
        m = min((m for m in measures if _same_row(c, m) and m.x0 > c.x0), key=lambda m: m.x0 - c.x0, default=None)
        if m is not None:
            found.append((c, m))
    tables: list[RiskTable] = []
    for i, (c, m) in enumerate(found):
        left_bound = found[i - 1][1].x1 if i else 0
        name = max((n for n in names if _same_row(n, c) and left_bound <= n.x0 < c.x0), key=lambda n: n.x0, default=None)
        tables.append(RiskTable(c.y0, name.x0 if name else -1, c.x0, m.x0, page.width))
    for table in tables:
        for other in tables:
            if other is table:
                continue
            if other.content_x > table.measure_x:  # bảng nằm bên phải
                table.right = min(table.right, other.name_x if other.name_x > 0 else other.content_x - 60)
            elif abs(other.content_x - table.content_x) < 5 and other.top > table.top:  # bảng xếp chồng bên dưới
                table.bottom = min(table.bottom, other.top - 30)
    return tables


def _row_boundaries(page: Page, table: RiskTable, name_lines: list[Line]) -> list[float]:
    rules = sorted(
        {round(y) for y, x0, x1 in page.rules if y > table.top + 8 and x1 > table.content_x and x0 < table.right}
    )
    merged: list[float] = []
    for y in rules:
        if not merged or y - merged[-1] > 4:
            merged.append(y)
    if len(merged) >= 2:
        return merged
    # Không có đường kẻ: mỗi hàng bắt đầu ở dòng đầu của tên rủi ro
    tops = [n.y0 - 2 for n in name_lines]
    return tops + [page.height]


def _group_names(lines: list[Line]) -> list[Line]:
    """Ghép tên rủi ro xuống dòng ('Rủi ro về chiến lược,' + 'tầm nhìn')."""
    merged: list[Line] = []
    for line in sorted(lines, key=lambda l: l.y0):
        prev = merged[-1] if merged else None
        if prev and line.y0 - prev.y1 < line.size * 0.8 and not line.text.startswith("Rủi ro"):
            prev.text = f"{prev.text} {line.text}"
            prev.y1 = line.y1
        else:
            merged.append(Line(**{**line.__dict__}))
    return merged


def _bullets(lines: list[Line]) -> list[str]:
    items: list[str] = []
    for line in sorted(lines, key=lambda l: (l.y0, l.x0)):
        text = line.text
        if text in ("•", "-", "–"):
            items.append("")
            continue
        if text.startswith(("•", "- ", "– ")):
            items.append(text.lstrip("•-– ").strip())
        elif items:
            items[-1] = f"{items[-1]} {text}".strip()
        else:
            items.append(text)
    return [_tidy(i) for i in items if i.strip()]


def _risks_in_table(page: Page, table: RiskTable) -> list[dict[str, Any]]:
    body = [l for l in page.lines if table.top + 8 < l.y0 < table.bottom and l.x0 < table.right - 2]
    name_col = [l for l in body if l.x1 <= table.content_x + 2 and (table.name_x < 0 or l.x0 >= table.name_x - 15)]
    if table.name_x < 0:  # không có tiêu đề "Tên rủi ro": cột tên = dải chữ sát bên trái cột nội dung
        starts = [l.x0 for l in name_col if l.text.startswith("Rủi ro")]
        left = max(starts) if starts else table.content_x - 250
        name_col = [l for l in name_col if l.x0 >= left - 40]
    names = [
        n for n in _group_names(name_col)
        if len(n.text) <= 90 and n.text[:1].isupper() and n.text.lower() not in HEADER_WORDS
    ]
    bounds = _row_boundaries(page, table, names)
    rows = []
    for name in names:
        center = (name.y0 + name.y1) / 2
        upper = max((b for b in bounds if b <= center), default=table.top)
        lower = min((b for b in bounds if b > center), default=min(page.height, table.bottom))
        in_row = [l for l in body if upper - 1 <= (l.y0 + l.y1) / 2 < lower and l.text.lower() not in HEADER_WORDS]
        content = [l for l in in_row if table.content_x - 10 <= l.x0 < table.measure_x - 5]
        measures = [l for l in in_row if l.x0 >= table.measure_x - 10]
        description = " ".join(_bullets(content))
        if description or measures:
            rows.append(
                {
                    "name": _tidy(name.text),
                    "description": _truncate(description, 600),
                    "mitigations": [_truncate(m, 300) for m in _bullets(measures)][:6],
                    "page": page.number,
                }
            )
    return rows


def extract_risks(pages: list[Page], limit: int = 20) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    carried: list[RiskTable] = []  # bố cục bảng của trang trước, dùng khi bảng kéo sang trang sau
    for page in pages:
        tables = _find_risk_tables(page)
        continued = not tables and carried
        if continued:
            tables = [RiskTable(0.0, t.name_x, t.content_x, t.measure_x, t.right) for t in carried[-1:]]
        found = [row for table in tables for row in _risks_in_table(page, table)]
        risks += found
        carried = tables if (found or (tables and not continued)) else []
    # Một rủi ro có thể bị cắt sang trang sau -> bỏ trùng theo tên
    unique: dict[str, dict[str, Any]] = {}
    for risk in risks:
        unique.setdefault(risk["name"].lower(), risk)
    return list(unique.values())[:limit]


# ====================================================================== Kế hoạch


def _to_number(text: str) -> float | None:
    text = text.strip().replace(" ", "")
    if PERCENT.match(text):
        text = text.rstrip("%")
    if not NUMBER.match(text):
        return None
    return float(text.replace(".", "").replace(",", "."))


def _plan_pages(pages: list[Page], plan_year: int) -> list[Page]:
    pattern = re.compile(rf"kế hoạch (?:năm |kinh doanh (?:năm )?)?{plan_year}|mục tiêu (?:năm )?{plan_year}", re.IGNORECASE)
    return [p for p in pages if pattern.search(p.text)]


def _plan_from_total_row(page: Page) -> dict[str, Any] | None:
    """Bảng: Khối | Doanh thu (năm trước, kế hoạch, %) | LNTT (năm trước, kế hoạch, %), lấy dòng 'Tổng'."""
    revenue_hdr = next((l for l in page.lines if l.text.lower() == "doanh thu"), None)
    profit_hdr = next((l for l in page.lines if l.text.lower().startswith("lợi nhuận trước thuế")), None)
    if revenue_hdr is None or profit_hdr is None:
        return None
    for total in (l for l in page.lines if l.text.lower() in ("tổng", "tổng cộng", "toàn tập đoàn")):
        cells = sorted(
            (l for l in page.lines if _same_row(l, total, 8) and l.x0 > total.x1 and _to_number(l.text) is not None),
            key=lambda l: l.x0,
        )
        # Tiêu đề nhóm cột ("Doanh thu") căn giữa trên 3 cột con nên không dùng x để gán; dùng thứ tự:
        # [DT năm trước, DT kế hoạch, %, LNTT năm trước, LNTT kế hoạch, %]
        values = [_to_number(c.text) for c in cells if "%" not in c.text]
        if revenue_hdr.x0 < profit_hdr.x0 and len(values) >= 4:
            return {
                "revenue_prev": values[0],
                "revenue": values[1],
                "profit_before_tax_prev": values[2],
                "profit_before_tax": values[3],
                "method": "bảng kế hoạch, dòng Tổng",
            }
    return None


def _percent_near(page: Page, label: Line, max_dy: float) -> float | None:
    """Tỷ lệ tăng trưởng in sát nhãn (vd '15,8%' ngay trên 'Doanh thu')."""
    best: tuple[float, float] | None = None
    for line in page.lines:
        if not PERCENT.match(line.text.replace(" ", "")):
            continue
        dist = abs(line.y0 - label.y0) + abs(line.x0 - label.x0) * 0.5
        if abs(line.y0 - label.y0) <= max_dy and (best is None or dist < best[0]):
            best = (dist, _to_number(line.text) or 0.0)
    return best[1] if best else None


def _value_near(page: Page, label: Line, max_dy: float) -> float | None:
    """Số lớn nhất (>= 1.000) nằm ngay dưới / cạnh nhãn, trong cùng cụm."""
    best: float | None = None
    for line in page.lines:
        value = _to_number(line.text)
        if value is None or value < 1000 or "%" in line.text:
            continue
        dy = line.y0 - label.y0
        if 0 <= dy <= max_dy and abs(line.x0 - label.x0) < page.width * 0.12:
            best = value if best is None else max(best, value)
    return best


def _plan_from_labels(page: Page) -> dict[str, Any] | None:
    revenue_lbl = next((l for l in page.lines if l.text.lower() == "doanh thu"), None)
    profit_lbl = next((l for l in page.lines if l.text.lower() == "lợi nhuận trước thuế"), None)
    if revenue_lbl is None:
        return None
    # Khoảng tìm theo cỡ chữ của nhãn: số liệu infographic thường in to ngay dưới nhãn
    revenue = _value_near(page, revenue_lbl, revenue_lbl.size * 6)
    profit = _value_near(page, profit_lbl, profit_lbl.size * 6) if profit_lbl else None
    if revenue is None:
        return None
    plan: dict[str, Any] = {"revenue": revenue, "profit_before_tax": profit, "method": "infographic, số cạnh nhãn"}
    # Không có số năm trước để tự tính -> chỉ ghi lại % báo cáo tự công bố
    if (pct := _percent_near(page, revenue_lbl, revenue_lbl.size * 6)) is not None:
        plan["revenue_growth_pct_reported"] = pct
    if profit_lbl and (pct := _percent_near(page, profit_lbl, profit_lbl.size * 6)) is not None:
        plan["profit_before_tax_growth_pct_reported"] = pct
    return plan


_TOTAL_IN_TEXT = re.compile(r"(?<!\w)Tổng(?: cộng)?\s+(\d{1,3}(?:\.\d{3})+)\s+(\d{1,3}(?:\.\d{3})+)(?!\d)")


def _plan_from_text(page: Page) -> dict[str, Any] | None:
    """Trang OCR (không có toạ độ cột): 'Doanh thu ... Tổng 52.618 61.850' trên cùng một dòng văn bản."""
    for line in page.lines:
        if "doanh thu" not in line.text.lower():
            continue
        tail = line.text[line.text.lower().index("doanh thu") :]
        if match := _TOTAL_IN_TEXT.search(tail):
            prev, plan = (_to_number(g) for g in match.groups())
            return {"revenue_prev": prev, "revenue": plan, "profit_before_tax": None, "method": "chữ OCR, dòng Tổng"}
    return None


def _growth_hints(page: Page) -> list[float]:
    return [v for l in page.lines if PERCENT.match(l.text.replace(" ", "")) for v in [_to_number(l.text)] if v is not None]


def extract_plan(pages: list[Page], report_year: int) -> dict[str, Any] | None:
    plan_year = report_year + 1
    for page in _plan_pages(pages, plan_year):
        plan = _plan_from_total_row(page) or _plan_from_labels(page) or _plan_from_text(page)
        if not plan or not plan.get("revenue"):
            continue
        plan.update({"year": plan_year, "unit": "tỷ đồng", "page": page.number})
        hints = _growth_hints(page)
        checks = []
        for key in ("revenue", "profit_before_tax"):
            prev = plan.get(f"{key}_prev")
            if prev and plan.get(key):
                growth = round((plan[key] / prev - 1) * 100, 1)
                plan[f"{key}_growth_pct"] = growth
                # Đối chiếu với % in trong báo cáo (sai lệch do làm tròn <= 0,2 điểm %)
                checks.append(any(abs(growth - h) <= 0.2 for h in hints))
        # None = không kiểm tra được: bố cục infographic (thiếu số năm trước) hoặc chữ OCR
        # (OCR hay đọc nhầm "%" thành "9": "17,5%" -> "17,59", so khớp % không còn tin cậy)
        ocr_source = plan["method"].startswith("chữ OCR")
        plan["verified"] = all(checks) if checks and not ocr_source else None
        return plan
    return None


# ====================================================================== Tầm nhìn / sứ mệnh

VISION_HEADING = re.compile(r"TẦM NHÌN|SỨ MỆNH|ĐỊNH HƯỚNG PHÁT TRIỂN|GIÁ TRỊ CỐT LÕI")
VISION_PHRASE = re.compile(
    r"tầm nhìn|sứ mệnh|mong muốn trở thành|hướng tới trở thành|mục tiêu trở thành|khát vọng", re.IGNORECASE
)


def _strip_leading_heading(para: str) -> str:
    """'SỨ MỆNH, GIÁ TRỊ CỐT LÕI FPT mong muốn...' -> 'FPT mong muốn...' (giữ tên viết hoa đứng trước chữ thường)."""
    words = para.split(" ")
    i = 0
    while i < len(words) and words[i].strip(",&-–:").isupper():
        i += 1
    if 3 <= i < len(words):
        if words[i][:1].islower():
            i -= 1
        return " ".join(words[i:])
    return para
BIO = re.compile(r"\b(Ông|Bà)\s+[A-ZĐ]")


def _paragraphs(page: Page) -> list[str]:
    """Ghép các dòng liền nhau (cùng lề trái, khoảng cách nhỏ) thành đoạn."""
    paras: list[list[Line]] = []
    for line in sorted(page.lines, key=lambda l: (l.y0, l.x0)):
        for para in reversed(paras[-4:]):
            last = para[-1]
            if abs(line.x0 - para[0].x0) < 12 and 0 <= line.y0 - last.y1 < last.size * 0.9:
                para.append(line)
                break
        else:
            paras.append([line])
    return [_tidy(" ".join(l.text for l in p)) for p in paras]


def extract_vision(pages: list[Page]) -> list[dict[str, Any]]:
    candidates: list[tuple[float, dict[str, Any]]] = []
    for page in pages[: max(10, int(len(pages) * 0.5))]:  # thường nằm ở nửa đầu báo cáo
        headings = [l.text for l in page.lines if VISION_HEADING.search(l.text) and l.text.isupper()]
        # Trang OCR: tiêu đề in hoa dính liền đoạn văn trên cùng một dòng ("SỨ MỆNH, ... FPT mong muốn...")
        for line in page.lines:
            prefix = line.text[: len(line.text) - len(_strip_leading_heading(line.text))].strip()
            if prefix and VISION_HEADING.search(prefix):
                headings.append(prefix)
        # Ưu tiên tiêu đề nói thẳng tầm nhìn / sứ mệnh hơn "06 GIÁ TRỊ CỐT LÕI"
        heading = next((h for h in headings if re.search("TẦM NHÌN|SỨ MỆNH", h)), headings[0] if headings else None)
        for para in _paragraphs(page):
            para = _strip_leading_heading(para)
            if len(para) > 700:  # đoạn OCR dài: chỉ giữ câu nêu tầm nhìn / sứ mệnh
                para = next((s for s in re.split(r"(?<=[.:;!?])\s+", para) if VISION_PHRASE.search(s)), para)
            if not (80 <= len(para) <= 700) or not VISION_PHRASE.search(para) or BIO.search(para):
                continue
            score = 3.0 if heading else 0.0
            # "sứ mệnh" đứng trơ (menu, tiêu đề) không cộng điểm; phải là câu nêu sứ mệnh
            score += 2 if re.search(r"mong muốn trở thành|hướng tới trở thành|tầm nhìn đến|sứ mệnh (?:của|là)", para, re.I) else 0
            score += 1 if re.search(r"\b20[2-4]\d\b", para) else 0
            candidates.append((score, {"text": para, "page": page.number, "heading": heading}))
    candidates.sort(key=lambda c: (-c[0], c[1]["page"]))
    best = candidates[0][0] if candidates else 0
    seen: set[str] = set()
    result = []
    for score, item in candidates:
        key = item["text"][:60]
        if score >= max(3, best - 1) and key not in seen:
            seen.add(key)
            result.append(item)
        if len(result) == 2:
            break
    return result


# ====================================================================== Chủ đề (arminer)

# exclude: nhóm từ điển không tính - "context_outcomes" của từ điển AI chứa cụm chung chung ("khách hàng",
# "tiết kiệm chi phí"...) mà chính tác giả ghi chú "không được kết luận AI chỉ từ hit";
# "ai_data" của Fintech trùng với chủ đề AI.
THEMES: list[dict[str, Any]] = [
    {"key": "ai", "label": "Trí tuệ nhân tạo", "file": "ai.yaml", "exclude": {"context_outcomes"}},
    {"key": "digital", "label": "Chuyển đổi số", "file": "digital_transformation.yaml", "exclude": set()},
    {"key": "esg", "label": "ESG", "file": "esg.yaml", "exclude": set(), "breakdown": True},
    {"key": "fintech", "label": "Fintech", "file": "fintech.yaml", "exclude": {"ai_data"}},
]
ESG_GROUPS = {"environment": "Môi trường", "social": "Xã hội", "governance": "Quản trị"}


@lru_cache(maxsize=None)
def _theme_matcher(file: str, exclude: frozenset[str]):
    from app.vendor.arminer.core.dictionary import Dictionary
    from app.vendor.arminer.mining.matcher import GenericFuzzyMatcher

    dictionary = Dictionary.from_yaml(VENDOR_DIR / "dictionaries" / file)
    categories = [c for c in dictionary.categories if c not in exclude]
    return GenericFuzzyMatcher(dictionary, categories=categories), dictionary


@lru_cache(maxsize=1)
def _ocr_engine():
    from app.core.config import settings
    from app.vendor.arminer.ocr.engine import OCREngine

    class PageCachedOCREngine(OCREngine):
        """OCR từng trang scan rồi lưu ra đĩa (theo mã băm file): báo cáo scan 150 trang mất ~1 giờ, bị gián
        đoạn (tắt máy, Docker sập) thì lần sau chạy tiếp từ trang dở thay vì OCR lại từ đầu."""

        cache_dir = Path(__file__).resolve().parents[2] / settings.DOCUMENT_DIR / "_ocr_cache"

        def _ocr_pages(self, doc, pdf_path, page_indices, dpi=None):
            folder = self.cache_dir / file_sha256(pdf_path)[:16]
            folder.mkdir(parents=True, exist_ok=True)
            texts = []
            for index in page_indices:
                cached = folder / f"page_ocr_{index}.txt"
                if cached.exists():
                    texts.append(cached.read_text(encoding="utf-8"))
                    continue
                [text] = super()._ocr_pages(doc, pdf_path, [index], dpi=dpi)
                cached.write_text(text, encoding="utf-8")
                texts.append(text)
            return texts

    return PageCachedOCREngine(ocr_backend="auto", dpi=200)


def extract_page_texts(pdf_path: str | Path, ocr: bool = True) -> tuple[list[str], list[int]]:
    """Chữ từng trang qua OCREngine của arminer. Trả (texts, số trang 1-based đã OCR)."""
    texts, scanned = _ocr_engine().extract_pages(pdf_path, ocr_mode="smart" if ocr else "fast")
    return texts, [i + 1 for i in scanned]


def mine_themes(page_texts: list[str], ocr_pages: list[int], examples: int = 3) -> list[dict[str, Any]]:
    """Mức độ đề cập từng chủ đề: số lần / 10.000 từ, từ khoá nổi bật, câu ví dụ kèm số trang."""
    from app.vendor.arminer.mining.snippet_extractor import SnippetExtractor

    full = "\n\n".join(page_texts)
    starts, offset = [], 0
    for text in page_texts:
        starts.append(offset)
        offset += len(text) + 2
    words = max(1, len(full.split()))
    snippets = SnippetExtractor()
    ocr_set = set(ocr_pages)
    shown: set[str] = set()  # câu đã làm ví dụ cho chủ đề trước (vd "AI" vừa thuộc AI vừa thuộc Chuyển đổi số)

    result = []
    for theme in THEMES:
        matcher, dictionary = _theme_matcher(theme["file"], frozenset(theme["exclude"]))
        matches = matcher.search(full, use_fuzzy=False)
        # Chữ OCR có thể sai vài ký tự -> khớp mờ riêng trên các trang OCR
        for page_no in ocr_pages:
            base = starts[page_no - 1]
            for m in matcher.fuzzy_search(page_texts[page_no - 1]):
                matches.append({**m, "position": m["position"] + base})
        for m in matches:
            m["page"] = bisect_right(starts, m["position"])

        keywords = Counter(m["keyword_canonical"] for m in matches)
        theme_result: dict[str, Any] = {
            "key": theme["key"],
            "label": theme["label"],
            "hits": len(matches),
            "per_10k_words": round(len(matches) / words * 10000, 1),
            "pages": len({m["page"] for m in matches}),
            "top_keywords": [{"keyword": k, "count": c} for k, c in keywords.most_common(8)],
            "fuzzy_hits": sum(m["match_type"] == "fuzzy" for m in matches),
            "examples": _pick_examples(full, matches, snippets, examples, ocr_set, shown),
        }
        if theme.get("breakdown"):
            by_cat = Counter(m.get("category") for m in matches)
            theme_result["breakdown"] = [
                {"key": cat, "label": ESG_GROUPS.get(cat, dictionary.categories[cat].display_name), "hits": by_cat.get(cat, 0)}
                for cat in dictionary.categories
                if cat not in theme["exclude"]
            ]
        result.append(theme_result)
    return result


def _is_prose(text: str) -> bool:
    """Loại menu / tiêu đề / dãy số: câu văn thật chủ yếu là chữ thường và ít token viết hoa toàn bộ."""
    tokens = [t for t in text.split() if any(ch.isalpha() for ch in t)]
    if len(tokens) < 8:
        return False
    shouting = sum(t.isupper() and len(t) > 1 for t in tokens) / len(tokens)
    digits = sum(t.strip(".,;:%()").isdigit() for t in text.split()) / max(1, len(text.split()))
    return shouting < 0.25 and digits < 0.2 and text.count("•") <= 1


def _pick_examples(
    full: str, matches: list[dict[str, Any]], snippets: Any, limit: int, ocr_pages: set[int], shown: set[str]
) -> list[dict[str, Any]]:
    """Câu ví dụ: văn xuôi (không phải dòng bảng số), mỗi trang tối đa 1 câu, ưu tiên từ khoá phổ biến nhất."""
    rank = Counter(m["keyword_canonical"] for m in matches)
    sentences = snippets._split_sentences(full)
    sentence_starts = [s for s, _ in sentences]
    chosen: list[dict[str, Any]] = []
    used_pages: set[int] = set()
    for m in sorted(matches, key=lambda m: (-rank[m["keyword_canonical"]], m["match_type"] != "exact", m["position"])):
        if m["page"] in used_pages or snippets._is_table_region(full, m["position"]):
            continue
        # Chỉ câu chứa từ khoá (extract_sentence_context lấy thêm ±1 câu nên hay mở đầu bằng câu không liên quan)
        idx = bisect_right(sentence_starts, m["position"]) - 1
        if idx < 0:
            continue
        start, end = sentences[idx]
        context = _tidy(full[start:end].replace("\n", " "))
        if not 60 <= len(context) <= 450 or not _is_prose(context) or context in shown:
            continue
        shown.add(context)
        chosen.append({"text": context, "page": m["page"], "keyword": _tidy(m["keyword_found"]), "ocr": m["page"] in ocr_pages})
        used_pages.add(m["page"])
        if len(chosen) == limit:
            break
    return chosen


# ====================================================================== Điều phối


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" ;")


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mine(pdf_path: str | Path, report_year: int, ocr: bool = True) -> dict[str, Any]:
    """Kết quả dạng JSON để lưu vào annual_reports.extracted_data.

    ocr=False: bỏ qua OCR trang scan (nhanh, dùng cho kiểm thử).
    """
    page_texts, ocr_pages = extract_page_texts(pdf_path, ocr=ocr)
    ocr_texts = {n: page_texts[n - 1] for n in ocr_pages}
    pages, warnings = load_pages(pdf_path, ocr_texts=ocr_texts)
    vision = extract_vision(pages)
    risks = extract_risks(pages)
    plan = extract_plan(pages, report_year)
    themes = mine_themes(page_texts, ocr_pages)
    if not vision:
        warnings.append("Không tìm thấy đoạn Tầm nhìn / Sứ mệnh")
    if not risks:
        note = " (có trang scan: bảng trên trang OCR không ghép được theo cột)" if ocr_pages else ""
        warnings.append(f"Không tìm thấy bảng quản trị rủi ro (Tên rủi ro | Nội dung | Biện pháp){note}")
    if plan is None:
        warnings.append(f"Không tìm thấy kế hoạch doanh thu năm {report_year + 1}")
    elif plan.get("verified") is False:
        warnings.append("Tăng trưởng tự tính từ kế hoạch không khớp tỷ lệ in trong báo cáo - cần kiểm tra lại")
    elif plan.get("verified") is None and plan["method"].startswith("chữ OCR"):
        warnings.append(f"Kế hoạch đọc bằng OCR từ trang scan {plan['page']} - nên đối chiếu với bản gốc")
    elif plan.get("verified") is None:
        warnings.append("Kế hoạch lấy từ infographic, không có số năm trước để tự kiểm tra chéo")
    return {
        "miner_version": MINER_VERSION,
        "report_year": report_year,
        "page_count": len(pages),
        "word_count": len(" ".join(page_texts).split()),
        "ocr_pages": ocr_pages,
        "sha256": file_sha256(pdf_path),
        "vision": vision,
        "risks": risks,
        "revenue_plan": plan,
        "themes": themes,
        "warnings": warnings,
    }
