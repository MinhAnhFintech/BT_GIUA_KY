"""Bóc tách Báo cáo tài chính (PDF) tiếng Việt: ý kiến kiểm toán + Báo cáo kết quả hoạt động kinh doanh.

Phần lớn BCTC trên CafeF là bản scan có chữ ký số / dấu đỏ (FPT 2025: 72/73 trang không có lớp chữ), nên:
1. Tìm trang: đọc tiêu đề từng trang (lớp chữ gốc, hoặc OCR phần đầu trang ~3 giây/trang), so khớp sau khi bỏ dấu
   để chịu được lỗi OCR ("KÉT QUẢ" / "KẾT QUẢ"). Dừng khi gặp báo cáo KQKD (thường trước trang 15).
2. Ý kiến kiểm toán: OCR đầy đủ trang báo cáo kiểm toán / soát xét, phân loại theo cụm từ chuẩn của VSA 700/705/706
   (chấp nhận toàn phần / ngoại trừ / trái ngược / từ chối), lấy tên công ty kiểm toán và "vấn đề cần nhấn mạnh".
3. KQKD: OCR có toạ độ (EasyOCR detail=1) hoặc lớp chữ gốc -> ghép số vào "Mã số" theo hàng, chia cột theo vị trí x,
   cột đầu = kỳ này. Số VND là số nguyên nên bỏ mọi dấu phân cách (OCR hay lẫn "," và ".").
4. Kiểm tra: (a) các đẳng thức của mẫu B02-DN (10 = 01 - 02, 60 = 50 - 51 - 52...) phát hiện lỗi OCR;
   (b) đối chiếu từng chỉ tiêu với số liệu VCI đang lưu cho cùng kỳ.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Callable

from app.services.financial_templates import (
    IDENTITIES,
    KEY_LINES,
    TEMPLATE_NAMES,
    TEMPLATES,
    detect_template,
    match_line,
)

logger = logging.getLogger(__name__)

MINER_VERSION = "1.2"
MAX_SCAN_PAGES = 25

# ---------------------------------------------------------------- Kiểm toán (VSA 700 / 705 / 706 / 2410)
OPINIONS = {
    "UNMODIFIED": "Chấp nhận toàn phần",
    "QUALIFIED": "Ngoại trừ",
    "ADVERSE": "Trái ngược",
    "DISCLAIMER": "Từ chối đưa ra ý kiến",
    "NOT_AUDITED": "Không kiểm toán / soát xét",
    "UNKNOWN": "Không xác định",
}
AUDITORS = [
    ("pricewaterhousecoopers", "PwC Việt Nam"), ("pwc", "PwC Việt Nam"), ("kpmg", "KPMG Việt Nam"),
    ("deloitte", "Deloitte Việt Nam"), ("ernst & young", "EY Việt Nam"), ("ernst", "EY Việt Nam"),
    ("grant thornton", "Grant Thornton Việt Nam"), ("bdo", "BDO Việt Nam"), ("mazars", "Forvis Mazars Việt Nam"),
    ("forvis", "Forvis Mazars Việt Nam"), ("uhy", "UHY Việt Nam"), ("rsm", "RSM Việt Nam"), ("crowe", "Crowe Việt Nam"),
    ("a&c", "Kiểm toán A&C"), ("aasc", "Kiểm toán AASC"), ("vaco", "Kiểm toán VACO"), ("cpa vietnam", "CPA Việt Nam"),
    ("an viet", "Kiểm toán An Việt"), ("afc", "Kiểm toán AFC"), ("moore", "Moore AISC"), ("aisc", "Moore AISC"),
    ("nexia", "Nexia STT"), ("kreston", "Kreston Việt Nam"), ("baker tilly", "Baker Tilly A&C"),
    ("asco", "Kiểm toán ASCO"), ("tham dinh gia", "Thẩm định giá Việt Nam (AVA)"),
]


def unaccent(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return re.sub(r"\s+", " ", "".join(c for c in text if unicodedata.category(c) != "Mn"))


# ====================================================================== Đọc trang (lớp chữ gốc hoặc OCR)


@dataclass
class Box:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2


class PdfReader:
    """Một trang = lớp chữ gốc nếu có (nhanh, chính xác), ngược lại OCR qua arminer/EasyOCR. Có cache."""

    def __init__(self, pdf_path: str | Path, ocr: bool = True, cache_dir: str | Path | None = None):
        import pymupdf

        self.doc = pymupdf.open(str(pdf_path))
        self.ocr = ocr
        self.ocr_pages: set[int] = set()
        self._text: dict[int, str] = {}
        self._boxes: dict[int, list[Box]] = {}
        self._rotation: dict[int, int] = {}  # góc xoay (độ) cần áp khi OCR từng trang scan
        self._titles: dict[int, str] = {}
        # Kết quả OCR lưu ra đĩa theo mã băm file: bóc tách lại (đổi luật, --force) không phải OCR lại
        self._cache: Path | None = None
        if cache_dir is not None:
            from app.services.annual_report_miner import file_sha256

            self._cache = Path(cache_dir) / file_sha256(pdf_path)[:16]
            self._cache.mkdir(parents=True, exist_ok=True)

    def _cached(self, kind: str, pno: int, compute: Callable[[], Any]) -> Any:
        import json

        if self._cache is None:
            return compute()
        path = self._cache / f"{kind}_{pno}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        value = compute()
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return value

    @property
    def page_count(self) -> int:
        return self.doc.page_count

    def _native(self, pno: int) -> str:
        return unicodedata.normalize("NFC", self.doc[pno].get_text())

    def has_text(self, pno: int) -> bool:
        return len(self._native(pno).strip()) >= 200

    def _reader(self):
        from app.services.annual_report_miner import _ocr_engine

        engine = _ocr_engine()
        return engine, engine._get_easyocr_reader()

    def _ocr_image(self, pno: int, dpi: int, top_fraction: float = 1.0):
        import pymupdf

        engine, _ = self._reader()
        # Bảng in khổ ngang thường bị scan dọc -> xoay ảnh theo hướng đã phát hiện ở bước đọc tiêu đề
        matrix = pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(self._rotation.get(pno, 0))
        image = engine._preprocess_image(self.doc[pno].get_pixmap(matrix=matrix))
        return image[: max(1, int(image.shape[0] * top_fraction))] if top_fraction < 1 else image

    # Từ tiếng Việt (không dấu) luôn có trên trang BCTC - dùng chấm điểm hướng xoay ảnh
    _VOCAB = frozenset(
        "bao cao tai chinh cong ty co phan nam ngay thang quy ket qua kinh doanh hoat dong hop nhat theo cua va "
        "loi nhuan doanh thu chi phi thue tong von ma so thuyet minh tien".split()
    )

    @classmethod
    def _readability(cls, text: str) -> int:
        return sum(t in cls._VOCAB for t in unaccent(text).split())

    @staticmethod
    def _garbled(text: str) -> bool:
        """OCR ảnh bị xoay cho ra toàn ký tự lẻ ("9 1 ? 7 1 1 9 2n2 j")."""
        tokens = text.split()
        return len(tokens) >= 15 and sum(len(t) <= 1 for t in tokens) / len(tokens) > 0.3

    def title(self, pno: int) -> str:
        """Chữ phần đầu trang - đủ để nhận ra tiêu đề báo cáo."""
        if self.has_text(pno):
            words = self.doc[pno].get_text("words")
            limit = self.doc[pno].rect.height * 0.45
            return " ".join(w[4] for w in words if w[1] < limit)
        if not self.ocr:
            return ""
        if pno not in self._titles:
            cached = self._cached("title", pno, lambda: self._ocr_title(pno))
            self._titles[pno] = cached["text"]
            self._rotation[pno] = cached["rotation"]
        return self._titles[pno]

    def _ocr_title(self, pno: int) -> dict[str, Any]:
        _, reader = self._reader()

        def read(rotation: int) -> str:
            self._rotation[pno] = rotation
            return " ".join(reader.readtext(self._ocr_image(pno, dpi=110, top_fraction=0.45), detail=0, paragraph=True))

        text = read(0)
        if self._garbled(text):
            # Thử các hướng khác, giữ hướng đọc được nhiều từ có nghĩa nhất (ít token 1 ký tự nhất)
            candidates = {0: text}
            for rotation in (90, 270, 180):
                candidates[rotation] = read(rotation)
                if not self._garbled(candidates[rotation]):
                    break
            best = max(candidates, key=lambda r: self._readability(candidates[r]))
            self._rotation[pno] = best
            text = candidates[best]
            if best:
                logger.info("Trang %d bị xoay, đọc lại với góc %d°", pno + 1, best)
        return {"text": text, "rotation": self._rotation.get(pno, 0)}

    def text(self, pno: int) -> str:
        if pno not in self._text:
            if self.has_text(pno):
                self._text[pno] = self._native(pno)
            elif self.ocr:
                self.title(pno)  # bảo đảm đã biết góc xoay của trang

                def ocr_text() -> str:
                    engine, reader = self._reader()
                    lines = reader.readtext(self._ocr_image(pno, dpi=170), detail=0, paragraph=True)
                    return engine._postprocess_vietnamese("\n".join(lines))

                self._text[pno] = self._cached("text", pno, ocr_text)
                self.ocr_pages.add(pno + 1)
            else:
                self._text[pno] = ""
        return self._text[pno]

    def boxes(self, pno: int) -> list[Box]:
        """Các ô chữ kèm toạ độ (đơn vị: pixel ảnh OCR hoặc point PDF - chỉ dùng tương đối trong trang)."""
        if pno not in self._boxes:
            if self.has_text(pno):
                self._boxes[pno] = [
                    Box(w[0], w[1], w[2], w[3], unicodedata.normalize("NFC", w[4]))
                    for w in self.doc[pno].get_text("words")
                ]
            elif self.ocr:
                self.title(pno)

                def ocr_boxes() -> list[list[Any]]:
                    _, reader = self._reader()
                    result = reader.readtext(self._ocr_image(pno, dpi=200), detail=1, paragraph=False)
                    return [
                        [float(min(p[0] for p in pts)), float(min(p[1] for p in pts)),
                         float(max(p[0] for p in pts)), float(max(p[1] for p in pts)), text]
                        for pts, text, _conf in result
                    ]

                self._boxes[pno] = [Box(*b) for b in self._cached("boxes", pno, ocr_boxes)]
                self.ocr_pages.add(pno + 1)
            else:
                self._boxes[pno] = []
        return self._boxes[pno]


# ====================================================================== Tìm trang


AUDIT_TITLES = ("bao cao kiem toan doc lap", "bao cao soat xet", "bao cao ket qua cong tac soat xet")
INCOME_TITLES = ("ket qua hoat dong kinh doanh", "bao cao ket qua hoat dong", "bao cao ket qua kinh doanh")
STATEMENT_TITLES = ("bang can doi ke toan", "luu chuyen tien te", "thuyet minh bao cao tai chinh")


def locate_pages(reader: PdfReader) -> dict[str, list[int]]:
    """{'audit': [trang 0-based], 'income': [trang]}. Bỏ qua trang mục lục (liệt kê mọi báo cáo)."""
    audit: list[int] = []
    income: list[int] = []
    for pno in range(min(reader.page_count, MAX_SCAN_PAGES)):
        # OCR hay chèn gạch giữa hai chữ ("ket qua hoat - dong") -> bỏ trước khi so khớp cụm từ
        title = re.sub(r"(?<=[a-z]) ?- ?(?=[a-z])", " ", unaccent(reader.title(pno)))
        # Mục lục liệt kê mọi mẫu biểu; OCR hay đọc "NỘI DUNG" thành "NỘl DUNG" -> chấp nhận "no[il] dung"
        forms = set(re.findall(r"mau so:? ?b ?0?(\d)\b", title))
        # "MỤC LỤC" hay bị OCR thành "myc lyc"; ngoài ra mục lục liệt kê >= 3 tên báo cáo kèm khoảng trang
        # ("6 - 11", "12 - 14") - thân bài báo cáo kiểm toán cũng kể tên các báo cáo nhưng không có khoảng trang
        names = sum(t in title for t in STATEMENT_TITLES + AUDIT_TITLES[:1] + ("tinh hinh tai chinh", "ket qua hoat dong"))
        ranges = len(re.findall(r"\b\d{1,3} ?- ?\d{1,3}\b", title))
        if (
            len(forms) >= 2
            or re.search(r"\bm[uy]c l[uy]c\b", title)
            or re.search(r"\bno[il] dung\b", title[:200])
            or (names >= 3 and ranges >= 2)
        ):
            continue
        # Tiêu đề thật nằm ở đầu trang (sau tên công ty, địa chỉ). Thân bài báo cáo kiểm toán / Ban Giám đốc cũng
        # nhắc "bảng cân đối kế toán", "kết quả hoạt động kinh doanh" nên không xét cả đoạn
        head = title[:260]
        # "Báo cáo tình hình tài chính" = bảng cân đối của ngân hàng; cụm "tình hình tài chính" trơn cũng có trong câu
        # ý kiến kiểm toán nên phải khớp nguyên cụm
        statement = any(t in head for t in STATEMENT_TITLES) or "bao cao tinh hinh tai chinh" in head
        audit_context = re.search(r"y ?kien|kiem toan vien|trung thuc va hop ly|trach nhiem|chung toi", title)
        # KQKD theo số hiệu mẫu: doanh nghiệp B02-DN; tổ chức tín dụng B03/TCTD (B02/TCTD là bảng cân đối).
        # OCR hay đọc "B03" thành "bo3" -> chấp nhận chữ o thay số 0
        if "tctd" in title:
            by_form = bool(re.search(r"\bb ?[o0]?[3j8] ?[/i]? ?tctd", title))  # OCR: "B03/" -> "bo3i", "boji"
        else:
            by_form = bool(re.search(r"mau( so)?:? ?b ?[o0]?2\b", title))
        is_income = not statement and (by_form or (any(t in head for t in INCOME_TITLES) and not audit_context))
        if is_income:
            income.append(pno)
            break
        # Báo cáo kiểm toán: tiêu đề có thể nằm dưới letterhead dài của hãng kiểm toán -> xét cả phần đầu trang;
        # trang 2 bắt đầu bằng "Ý kiến của kiểm toán viên"
        board_report = re.search(r"bao cao cua ban (dieu hanh|giam doc|tong giam doc|quan tri)", head)
        if (any(t in title for t in AUDIT_TITLES) and not board_report) or re.search(
            r"(y ?)?kien cua kiem toan vien|ket luan cua kiem toan vien|co so (cua )?y kien", head
        ):
            audit.append(pno)
        elif audit and pno == audit[-1] + 1 and not statement and not re.search(r"mau so:? ?b ?0?\d\b", title):
            audit.append(pno)  # báo cáo kiểm toán dài 2-3 trang, trang sau không lặp tiêu đề
    return {"audit": audit[:4], "income": income}


# ====================================================================== Ý kiến kiểm toán


def analyze_audit(texts: list[str], assurance: str | None) -> dict[str, Any]:
    if not texts:
        return {"opinion": "NOT_AUDITED" if assurance is None else "UNKNOWN", "opinion_label":
                OPINIONS["NOT_AUDITED" if assurance is None else "UNKNOWN"], "auditor": None,
                "excerpt": None, "emphasis_of_matter": None, "pages": []}
    original = "\n".join(texts)
    plain = unaccent(original)
    if re.search(r"tu choi (dua ra )?(y kien|ket luan)", plain):
        opinion = "DISCLAIMER"
    elif re.search(r"(y kien|ket luan)( kiem toan)? trai nguoc", plain):
        opinion = "ADVERSE"
    elif re.search(r"(y kien|ket luan)( kiem toan| soat xet)? ngoai tru|co so cua (y kien|ket luan).{0,20}ngoai tru|ngoai tru (anh huong|nhung anh huong)", plain):
        opinion = "QUALIFIED"
    elif "trung thuc va hop ly" in plain or "y kien cua kiem toan vien" in plain or "ket luan cua kiem toan vien" in plain:
        opinion = "UNMODIFIED"
    else:
        opinion = "UNKNOWN"

    auditor = next((name for key, name in AUDITORS if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", plain)), None)
    return {
        "opinion": opinion,
        "opinion_label": OPINIONS[opinion],
        "auditor": auditor,
        # Câu kết luận của kiểm toán viên; "trung thực và hợp lý" cũng có trong đoạn trách nhiệm của Ban Giám đốc
        "excerpt": _sentence_with(
            original,
            ("theo ý kiến của chúng tôi", "ý kiến kiểm toán ngoại trừ", "kết luận ngoại trừ", "từ chối đưa ra",
             "trái ngược", "theo kết luận của chúng tôi", "chúng tôi không thấy có vấn đề"),
        ),
        "emphasis_of_matter": _section_after(original, "vấn đề cần nhấn mạnh"),
    }


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-ỸĐ])", flat) if s.strip()]


def _sentence_with(text: str, needles: tuple[str, ...]) -> str | None:
    for needle in needles:
        for s in _sentences(text):
            plain = unaccent(s)
            if unaccent(needle) not in plain:
                continue
            # OCR không có dấu chấm giữa tiêu đề trang và câu kết luận -> cắt từ "Theo ý kiến / kết luận..."
            if needle.startswith("theo ") or needle.startswith("chúng tôi"):
                s = s[plain.index(unaccent(needle)) :]
                s = s[0].upper() + s[1:]
            if len(s) > 700:  # OCR thiếu dấu chấm -> câu dính liền đoạn sau
                s = s[:600].rsplit(" ", 1)[0] + "…"
            if len(s) >= 40:
                return s
    return None


def _section_after(text: str, heading: str, limit: int = 600) -> str | None:
    plain = unaccent(text)
    idx = plain.find(unaccent(heading))
    if idx < 0:
        return None
    # unaccent giữ nguyên độ dài ký tự (NFC -> bỏ dấu) gần đúng: cắt trên bản gốc đã gộp khoảng trắng
    flat = re.sub(r"\s+", " ", text)
    start = unaccent(flat).find(unaccent(heading))
    body = flat[start + len(heading) : start + len(heading) + limit].strip(" :.-")
    # Đoạn nhấn mạnh mở đầu bằng "Chúng tôi (xin) lưu ý..." - bỏ chữ rác từ con dấu đỏ đứng trước
    lead = re.search(r"Chúng tôi (xin )?lưu ý|Như trình bày|Chúng tôi muốn lưu ý", body)
    body = body[lead.start() :] if lead else body
    stop = re.search(
        r"(Vấn đề khác|Ý kiến|(?<!\w)kiến kiểm toán của chúng tôi|Kết luận của chúng tôi|Trách nhiệm|Hà Nội, ngày|"
        r"TP\.? ?Hồ Chí Minh, ngày)",
        body,
    )
    body = body[: stop.start()] if stop else body
    return body.strip(" .") + "." if body.strip(" .") else None


# ====================================================================== Bảng KQKD


NUMBER_RE = re.compile(r"^\(?-?\d{1,3}(?:[.,\s]?\d{3})+\)?$|^\(?-?\d{4,}\)?$")
CODE_RE = re.compile(r"^(\d{2})[.,:]?$")
UNIT_RE = {
    1_000_000: re.compile(r"trieu (dong|vnd|vnđ)|don vi tinh:? ?trieu|(vnd|dong) ?trieu|million"),
    1_000: re.compile(r"nghin (dong|vnd)|ngan dong|\(000 ?(vnd|dong)\)|vnd ?'?000"),
}


def parse_number(text: str) -> int | None:
    t = text.strip().replace(" ", "")
    if not NUMBER_RE.match(t):
        return None
    negative = t.startswith("(") or t.startswith("-")
    digits = re.sub(r"\D", "", t)
    return -int(digits) if negative else int(digits)


def _columns(xs: list[float], gap: float) -> list[float]:
    """Gom vị trí x của các ô số thành cột (tâm cột), trái -> phải."""
    groups: list[list[float]] = []
    for x in sorted(xs):
        if groups and x - groups[-1][-1] <= gap:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [median(g) for g in groups if len(g) >= 3]


MULTI_NUMBER_RE = re.compile(r"\(?-?\d{1,3}(?:[.,]\d{3})+\)?")


def split_merged_numbers(boxes: list[Box]) -> list[Box]:
    """EasyOCR hay gộp các cột số sát nhau thành một ô ("55.158.902.298.90135.910.519.111.209").
    Số VND chia nhóm 3 chữ số nên tách lại được; vị trí x của từng số chia theo tỉ lệ ký tự trong ô."""
    out: list[Box] = []
    for b in boxes:
        text = b.text.strip().strip("'`\"|[]")
        found = list(MULTI_NUMBER_RE.finditer(text))
        if len(found) < 2 or sum(len(m[0]) for m in found) < len(re.sub(r"\s", "", text)) * 0.8:
            out.append(b)
            continue
        width = (b.x1 - b.x0) / max(1, len(text))
        out += [Box(b.x0 + m.start() * width, b.y0, b.x0 + m.end() * width, b.y1, m[0]) for m in found]
    return out


def _lines(boxes: list[Box], tolerance: float) -> list[list[Box]]:
    lines: list[list[Box]] = []
    for b in sorted(boxes, key=lambda b: b.yc):
        if lines and b.yc - median(x.yc for x in lines[-1]) <= tolerance:
            lines[-1].append(b)
        else:
            lines.append([b])
    return [sorted(line, key=lambda b: b.x0) for line in lines]


def parse_income_statement(
    boxes: list[Box], page_text: str, template: str = "DN", min_lines: int = 3
) -> dict[str, Any] | None:
    if not boxes:
        return None
    width = max(b.x1 for b in boxes)
    heights = [b.y1 - b.y0 for b in boxes if b.y1 > b.y0]
    line_h = median(heights) if heights else 10.0

    boxes = split_merged_numbers(boxes)
    # 1. Cột số: căn lề phải -> gom theo mép phải của các số lớn (>= 1.000 hoặc trong ngoặc)
    big = [b for b in boxes if (v := parse_number(b.text)) is not None and (abs(v) >= 1000 or "(" in b.text)
           and b.x0 > width * 0.3]
    cols = _columns([b.x1 for b in big], gap=width * 0.04)
    if not cols:
        return None
    first_col_left = min(b.x0 for b in big if abs(b.x1 - cols[0]) <= width * 0.04)

    def column_of(b: Box) -> int | None:
        i = min(range(len(cols)), key=lambda i: abs(cols[i] - b.x1))
        return i if abs(cols[i] - b.x1) <= width * 0.03 else None

    # 2. Dòng: nhãn (bên trái cột mã/thuyết minh), mã số in (2 chữ số), giá trị theo cột
    multiplier = 1
    plain_page = unaccent(page_text)
    for factor, pattern in UNIT_RE.items():
        if pattern.search(plain_page):
            multiplier = factor
            break

    rows: list[dict[str, Any]] = []
    pending: dict[str, Any] = {"label": [], "printed_code": None}
    for line in _lines(boxes, tolerance=line_h * 0.6):
        label_parts, values, printed = [], {}, None
        for b in line:
            text = b.text.strip()
            if b.x1 <= first_col_left - width * 0.005:
                m = CODE_RE.match(text)
                # Mã số nằm sát cột số (sau phần nhãn); số thứ tự đầu dòng (x nhỏ) không phải mã
                if m and b.x0 > width * 0.3:
                    # Cột "Mã số" đứng trước cột "Thuyết minh" (cũng có số 2 chữ số: 26, 27...) -> lấy ô đầu tiên
                    printed = printed or m[1]
                elif not re.fullmatch(r"[\dIVX().,\s]{1,6}", text):  # bỏ STT, số thuyết minh "26", "5(b)"
                    label_parts.append(text)
            elif (v := parse_number(text)) is not None and (col := column_of(b)) is not None:
                values.setdefault(col, v)
        if printed and pending["printed_code"]:
            # dòng mới có mã riêng trong khi dòng trước chưa nhận được số (vd "-", hoặc OCR đọc hỏng số)
            # -> chốt dòng trước, không để tên của nó dồn sang dòng này
            rows.append({**pending, "values": {}})
            pending = {"label": [], "printed_code": None}
        pending["label"] += label_parts
        pending["printed_code"] = pending["printed_code"] or printed
        if values:
            rows.append({**pending, "values": values})
            pending = {"label": [], "printed_code": None}

    # 3. Gán chỉ tiêu theo tên dòng; với mẫu DN chuẩn, dòng không nhận ra tên thì dùng mã số in (>= 80% dòng khớp)
    specs = TEMPLATES[template]
    by_code = {s.code: s for s in specs if s.code}
    for row in rows:
        row["label_text"] = re.sub(r"\s+", " ", " ".join(row["label"])).strip()
        row["spec"] = match_line(template, unaccent(row["label_text"]))
    agree = [r for r in rows if r["spec"] and r["spec"].code and r["printed_code"]]
    standard = bool(agree) and sum(r["spec"].code == r["printed_code"] for r in agree) / len(agree) >= 0.8

    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        spec = row["spec"] or (by_code.get(row["printed_code"]) if standard else None)
        if spec is None or spec.key in found or not row["values"]:
            continue
        scale = 1 if spec.per_share else multiplier
        found[spec.key] = {
            "key": spec.key,
            "code": spec.code,
            "label": spec.label,
            "source_label": row["label_text"][:120],
            "printed_code": row["printed_code"],
            "current": row["values"][0] * scale if 0 in row["values"] else None,
            "previous": row["values"][1] * scale if 1 in row["values"] else None,
        }
    if len(found) < min_lines:
        return None
    lines_out = [found[s.key] for s in specs if s.key in found]
    # Thứ tự hiển thị theo mã chuẩn (DN) hoặc thứ tự xuất hiện trên báo cáo
    if template == "DN":
        lines_out.sort(key=lambda l: l["code"] or "99")
    return {
        "template": template,
        "template_name": TEMPLATE_NAMES[template],
        "unit_multiplier": multiplier,
        "columns": len(cols),
        "standard_codes": standard,
        "lines": lines_out,
        "missing_key_lines": [k for k in KEY_LINES[template] if k not in found],
        "checks": check_identities(template, {l["key"]: l["current"] for l in lines_out if l["current"] is not None}),
    }


def check_identities(template: str, values: dict[str, int]) -> list[dict[str, Any]]:
    results = []
    for label, target, terms, optional in IDENTITIES[template]:
        if target not in values or any(k not in values and k not in optional for _, k in terms):
            continue
        actual = values[target]
        tolerance = max(2_000_000, abs(actual) * 0.0005)
        # Hai quy ước trình bày: doanh nghiệp ghi chi phí số dương, ngân hàng ghi chi phí trong ngoặc (số âm)
        printed = sum(sign * values.get(k, 0) for sign, k in terms)
        absolute = sum(values.get(k, 0) if sign > 0 else -abs(values.get(k, 0)) for sign, k in terms)
        expected = printed if abs(printed - actual) <= tolerance else absolute
        results.append({"formula": label, "ok": abs(expected - actual) <= tolerance, "expected": expected, "actual": actual})
    return results


# ====================================================================== Đối chiếu với dữ liệu VCI


def compare_with_reference(
    lines: list[dict[str, Any]], reference: dict[str, float] | None, template: str
) -> list[dict[str, Any]]:
    """reference: income_statement của VCI (đơn vị đồng, chi phí mang dấu âm). So sánh trị tuyệt đối."""
    if not reference:
        return []
    allowed = {s.key for s in TEMPLATES[template] if s.reference}
    out = []
    for line in lines:
        ref = reference.get(line["key"])
        if line["key"] not in allowed or ref is None or line["current"] is None:
            continue
        pdf_value, ref_value = abs(line["current"]), abs(float(ref))
        if ref_value == 0 and line["key"].startswith("eps"):
            continue  # VCI để EPS = 0 với ngân hàng / CTCK
        diff = abs(pdf_value - ref_value)
        base = max(ref_value, 1.0)
        out.append({
            "key": line["key"],
            "label": line["label"],
            "pdf": line["current"],
            "reference": float(ref),
            "diff_pct": round(diff / base * 100, 3),
            "match": diff <= max(1_000_000, base * 0.001),  # lệch <= 0,1% hoặc 1 triệu đồng
        })
    return out


# ====================================================================== Điều phối


def mine_financial_statement(
    pdf_path: str | Path,
    assurance: str | None,
    reference: dict[str, float] | None = None,
    company_type: str | None = None,
    ocr: bool = True,
    progress: Callable[[str], None] | None = None,
    cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """company_type: CT / NH / CK / BH (loại hình VCI) -> chọn mẫu B02 tương ứng."""
    reader = PdfReader(pdf_path, ocr=ocr, cache_dir=cache_dir)
    say = progress or (lambda msg: logger.info(msg))
    pages = locate_pages(reader)
    say(f"{Path(pdf_path).name}: kiểm toán {[p + 1 for p in pages['audit']]}, KQKD {[p + 1 for p in pages['income']]}")

    audit = analyze_audit([reader.text(p) for p in pages["audit"]], assurance)
    audit["pages"] = [p + 1 for p in pages["audit"]]

    income = None
    template = detect_template(company_type, "")
    if pages["income"]:
        pno = pages["income"][0]
        page_text = reader.text(pno)
        template = detect_template(company_type, unaccent(reader.title(pno)))
        # Trang đầu chỉ cần nhận ra 1 dòng: mẫu CTCK / TCTD dài 2-3 trang, trang đầu toàn chi tiết doanh thu
        income = parse_income_statement(reader.boxes(pno), page_text, template, min_lines=1)
        # Bảng dài nhiều trang: còn thiếu chỉ tiêu chính thì đọc tiếp tối đa 2 trang nếu vẫn là KQKD
        nxt = pno + 1
        while income is not None and income["missing_key_lines"] and nxt < min(reader.page_count, pno + 3):
            next_title = unaccent(reader.title(nxt))
            if "luu chuyen" in next_title or "can doi" in next_title or "von chu so huu" in next_title:
                break
            extra = parse_income_statement(reader.boxes(nxt), reader.text(nxt), template, min_lines=1)
            if extra:
                known = {l["key"] for l in income["lines"]}
                income["lines"] += [l for l in extra["lines"] if l["key"] not in known]
                found = {l["key"] for l in income["lines"]}
                income["missing_key_lines"] = [k for k in KEY_LINES[template] if k not in found]
                income["checks"] = check_identities(
                    template, {l["key"]: l["current"] for l in income["lines"] if l["current"] is not None}
                )
                income["last_page"] = nxt + 1
            nxt += 1
        if income is not None:
            income["page"] = pno + 1
            income["reconciliation"] = compare_with_reference(income["lines"], reference, template)

    warnings = []
    if not pages["income"]:
        warnings.append(f"Không tìm thấy trang Báo cáo kết quả hoạt động kinh doanh trong {MAX_SCAN_PAGES} trang đầu")
    elif income is None:
        warnings.append(f"Không đọc được bảng KQKD theo mẫu {TEMPLATE_NAMES[template]}")
    else:
        if income["missing_key_lines"]:
            names = {s.key: s.label for s in TEMPLATES[template]}
            warnings.append("Thiếu chỉ tiêu: " + ", ".join(names[k] for k in income["missing_key_lines"]))
        failed = [c["formula"] for c in income["checks"] if not c["ok"]]
        if failed:
            warnings.append(f"Sai đẳng thức ({'; '.join(failed)}) - có thể OCR đọc nhầm số, cần đối chiếu bản gốc")
        mismatched = [r["label"] for r in income.get("reconciliation", []) if not r["match"]]
        if mismatched:
            # Số trong PDF tự cân đối -> chênh lệch là giữa hai nguồn (vd VCI dùng số đã điều chỉnh), không phải lỗi đọc
            complete = len(income["checks"]) == len(IDENTITIES[template]) and not failed
            cause = ("số trong PDF tự cân đối nên nhiều khả năng VCI dùng số liệu đã điều chỉnh" if complete
                     else "có thể do OCR đọc nhầm dòng / số, cần đối chiếu bản gốc")
            warnings.append(f"Lệch với dữ liệu hệ thống (VCI): {', '.join(mismatched)} - {cause}")
    if assurance and audit["opinion"] == "UNKNOWN":
        warnings.append("Báo cáo có kiểm toán/soát xét nhưng không nhận diện được ý kiến kiểm toán")

    return {
        "miner_version": MINER_VERSION,
        "page_count": reader.page_count,
        "ocr_pages": sorted(reader.ocr_pages),
        "audit": audit,
        "income_statement": income,
        "warnings": warnings,
    }
