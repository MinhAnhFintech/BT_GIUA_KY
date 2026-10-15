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

MINER_VERSION = "1.7"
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

    def __init__(self, pdf_path: str | Path, ocr: bool = True, cache_dir: str | Path | None = None,
                 *, force_ocr: bool = False):
        import pymupdf

        self.doc = pymupdf.open(str(pdf_path))
        self.ocr = ocr
        self.force_ocr = force_ocr
        self.ocr_pages: set[int] = set()
        self._text: dict[int, str] = {}
        self._boxes: dict[int, list[Box]] = {}
        self._rotation: dict[int, int] = {}  # góc xoay (độ) cần áp khi OCR từng trang scan
        self._titles: dict[int, str] = {}
        # Kết quả OCR lưu ra đĩa theo mã băm file: bóc tách lại (đổi luật, --force) không phải OCR lại
        self._cache: Path | None = None
        if cache_dir is not None:
            from app.services.annual_report_miner import file_sha256

            self._cache = Path(cache_dir) / file_sha256(pdf_path)[:16] / f"reader_v2_{int(force_ocr)}"
            self._cache.mkdir(parents=True, exist_ok=True)

    def _cached(self, kind: str, pno: int, compute: Callable[[], Any]) -> Any:
        import json

        if self._cache is None:
            return compute()
        path = self._cache / f"{kind}_{pno}.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                logger.warning("Đọc lại cache chưa hoàn chỉnh: %s", path.name)
        value = compute()
        from uuid import uuid4
        tmp = path.with_suffix(f".{uuid4().hex}.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return value

    @property
    def page_count(self) -> int:
        return self.doc.page_count

    def _native(self, pno: int) -> str:
        return unicodedata.normalize("NFC", self.doc[pno].get_text())

    def has_text(self, pno: int) -> bool:
        return not self.force_ocr and self.native_text_usable(self._native(pno))

    @classmethod
    def native_text_usable(cls, text: str) -> bool:
        tokens = re.findall(r"[a-z]+", unaccent(text))
        useful = sum(t in cls._VOCAB for t in tokens)
        letters = [c for c in text if c.isalpha()]
        accent_ratio = sum(ord(c) > 127 for c in letters) / max(1, len(letters))
        words = re.findall(r"\w+", text)
        broken_case = sum(sum(c.isupper() for c in w) > 2 and any(c.islower() for c in w)
                          for w in words) / max(1, len(words))
        vocabulary_ok = useful >= 5 and useful / max(1, len(tokens)) >= 0.25
        unicode_ok = accent_ratio >= 0.08 and broken_case < 0.02
        return len(text.strip()) >= 200 and (vocabulary_ok or unicode_ok) and "\ufffd" not in text and not cls._garbled(text)

    def close(self) -> None:
        self.doc.close()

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
        "loi nhuan doanh thu chi phi thue tong von ma so thuyet minh tien ngan hang lai nhap trieu dong "
        "kiem toan soat xet chung toi trung thuc hop ly "
        "the financial statements income profit loss cash flows company year ended of and to in".split()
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
            return " ".join(reader.readtext(self._ocr_image(pno, dpi=170, top_fraction=0.45), detail=0, paragraph=True))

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
                    _, reader = self._reader()
                    # Retain source evidence; never "correct" numbers or quotations with a spelling dictionary.
                    lines = reader.readtext(self._ocr_image(pno, dpi=260), detail=0, paragraph=True)
                    return "\n".join(lines)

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
                    result = reader.readtext(self._ocr_image(pno, dpi=260), detail=1, paragraph=False)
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


def locate_pages(reader: PdfReader, scan_all: bool = False) -> dict[str, list[int]]:
    """{'audit': [trang 0-based], 'income': [trang]}. Bỏ qua trang mục lục (liệt kê mọi báo cáo)."""
    audit: list[int] = []
    income: list[int] = []
    for pno in range(reader.page_count if scan_all else min(reader.page_count, MAX_SCAN_PAGES)):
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
            by_form = bool(re.search(r"\bb ?[o0]?[3j8] ?a? ?[/i]? ?tctd", title))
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
    elif re.search(r"(?:theo y kien|theo ket luan|chung toi khong (?:thay|nhan thay)).{0,1200}trung thuc va hop ly", plain):
        opinion = "UNMODIFIED"
    else:
        opinion = "UNKNOWN"

    auditor = next((name for key, name in AUDITORS if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", plain)), None)
    return {
        "opinion": opinion,
        "opinion_label": OPINIONS[opinion],
        "auditor": auditor,
        # Câu kết luận của kiểm toán viên; "trung thực và hợp lý" cũng có trong đoạn trách nhiệm của Ban Giám đốc
        "excerpt": _sentence_with(original, CONCLUSION_PATTERNS),
        "emphasis_of_matter": _section_after(original, "vấn đề cần nhấn mạnh"),
    }


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-ỸĐ])", flat) if s.strip()]


# Câu kết luận của kiểm toán viên (văn bản đã bỏ dấu), theo thứ tự ưu tiên; (mẫu, có cắt câu từ chỗ khớp không).
# Chịu lỗi OCR trong từ: "chúng Lôi" (tôi), "cúa" (của), "cá vẩn đề" (có vấn đề) - FPT 1632 trước đây mất trích dẫn
# vì so nguyên văn "chúng tôi không thấy có vấn đề".
_W = r"\w{2,4}"  # một từ ngắn có thể bị OCR đọc sai chữ
CONCLUSION_PATTERNS: tuple[tuple[str, bool], ...] = (
    (rf"theo y ki\w{{0,3}}n c\w{{1,3}} chung {_W}", True),
    (r"y ki\w{0,3}n kiem toan ngoai tru", False),
    (r"ket luan ngoai tru", False),
    (r"tu choi dua ra", False),
    (r"trai nguoc", False),
    (rf"theo ket luan c\w{{1,3}} chung {_W}", True),
    # BCTC soát xét: "Căn cứ trên kết quả soát xét của chúng tôi, chúng tôi không thấy có vấn đề gì..."
    (r"can cu tren ket qua soat xet", True),
    (rf"chung {_W} khong (?:nhan )?thay \w{{1,3}} {_W} de", True),
)


def _sentence_with(text: str, patterns: tuple[tuple[str, bool], ...]) -> str | None:
    for pattern, cut in patterns:
        for s in _sentences(text):
            plain = unaccent(s)
            found = re.search(pattern, plain)
            if not found:
                continue
            # OCR không có dấu chấm giữa tiêu đề trang và câu kết luận -> cắt từ "Theo ý kiến / Căn cứ..."
            # (unaccent giữ nguyên độ dài từng ký tự nên vị trí trên bản bỏ dấu dùng được cho bản gốc)
            if cut and len(plain) == len(s):
                s = s[found.start():]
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


# OCR hay làm hỏng dấu phân cách nghìn: "400.471.612.,217" (hai dấu), "1016.967.578" (mất dấu sau nhóm đầu)
NUMBER_RE = re.compile(r"^\(?-?(?:\d+(?:[.,\s]{1,2}\d{3})+|\d+)\)?$")
CODE_RE = re.compile(r"^(\d{2})[.,:]?$")
UNIT_RE = {
    1_000_000_000: re.compile(r"\bty (dong|vnd)\b|billion"),
    1_000_000: re.compile(r"trieu (dong|vnd|vnđ)|don vi tinh:? ?trieu|(vnd|dong) ?trieu|million"),
    1_000: re.compile(r"nghin (dong|vnd)|ngan dong|\(000 ?(vnd|dong)\)|vnd ?'?000"),
}


def detect_unit(text: str) -> tuple[int, bool]:
    plain = unaccent(text)
    for factor, pattern in UNIT_RE.items():
        if pattern.search(plain):
            return factor, True
    # Do not infer the table unit from the EPS label "đồng/cổ phiếu".
    return 1, bool(re.search(r"don vi(?: tinh)?:?\s*(?:dong|vnd)\b|\bunit:?\s*vnd\b", plain))


def detect_period_basis(text: str, columns: int) -> str:
    """Kỳ của hai cột số đầu (kỳ này / cùng kỳ) - cần biết trước khi chọn số VCI để đối chiếu.

    QUARTER: số riêng của quý; CUMULATIVE: lũy kế 6/9 tháng; UNKNOWN: không đủ căn cứ, không được đoán.
    """
    plain = unaccent(text)
    cumulative = re.search(r"\b(sau|chin|6|9) thang\b|ban nien|luy ke", plain)
    if columns >= 4 and cumulative:
        return "QUARTER"  # bố cục quý: quý này, quý trước | lũy kế năm nay, lũy kế năm trước
    if cumulative:
        return "CUMULATIVE"
    if re.search(r"\bquy (i{1,3}|iv|[1-4])\b", plain):
        return "QUARTER"
    return "UNKNOWN"


def parse_number(text: str) -> int | None:
    t = text.strip().strip("|'`\"").replace(" ", "")
    if t.startswith("[") and t.endswith("]"):
        t = t[1:-1]
    if "[" in t or "]" in t:
        return None  # unmatched '[' can be a misread leading digit; do not turn 140 into 40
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
    code_headers = [b.xc for b in boxes if re.fullmatch(r"ma(?: so)?", unaccent(b.text).strip())
                    and b.x0 > width * 0.3 and b.x1 < first_col_left]
    code_x = median(code_headers) if code_headers else None

    def column_of(b: Box) -> int | None:
        i = min(range(len(cols)), key=lambda i: abs(cols[i] - b.x1))
        return i if abs(cols[i] - b.x1) <= width * 0.03 else None

    # 2. Dòng: nhãn (bên trái cột mã/thuyết minh), mã số in (2 chữ số), giá trị theo cột
    multiplier, unit_confirmed = detect_unit(page_text)

    rows: list[dict[str, Any]] = []
    pending: dict[str, Any] = {"label": [], "printed_code": None}
    for line in _lines(boxes, tolerance=line_h * 0.6):
        label_parts, values, printed = [], {}, None
        for b in line:
            text = b.text.strip()
            if b.x1 <= first_col_left - width * 0.005:
                m = CODE_RE.match(text)
                # Mã số nằm sát cột số (sau phần nhãn); số thứ tự đầu dòng (x nhỏ) không phải mã
                if m and b.x0 > width * 0.3 and (code_x is None or abs(b.xc - code_x) < width * 0.03):
                    # Cột "Mã số" đứng trước cột "Thuyết minh" (cũng có số 2 chữ số: 26, 27...) -> lấy ô đầu tiên
                    printed = printed or m[1]
                elif not re.fullmatch(r"[\dIVX().,\s]{1,6}", text):  # bỏ STT, số thuyết minh "26", "5(b)"
                    label_parts.append(text)
            elif (v := parse_number(text)) is not None and (col := column_of(b)) is not None:
                values.setdefault(col, v)
        fragment = unaccent(" ".join(label_parts)).strip(" .:-")
        if not values and not printed and rows and not pending["label"] and fragment in {
            "hien hanh", "hoan lai", "tuong tu", "ngan hang me", "cong ty me", "khong kiem soat",
        }:
            rows[-1]["label"] += label_parts
            continue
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
    if not standard:
        _infer_by_position(rows, specs)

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
            "printed_code": row["printed_code"] if template == "DN" else None,
            "raw_current": row["values"].get(0), "raw_previous": row["values"].get(1),
            # Nguồn đơn vị của riêng dòng này: số đọc từ trang nào, quy đổi theo hệ số nào
            "unit_multiplier": scale, "unit_confirmed": bool(unit_confirmed or spec.per_share),
            "current": row["values"][0] * scale if 0 in row["values"] and (unit_confirmed or spec.per_share) else None,
            "previous": row["values"][1] * scale if 1 in row["values"] and (unit_confirmed or spec.per_share) else None,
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
        "unit_confirmed": unit_confirmed,
        "columns": len(cols),
        "period_basis": detect_period_basis(page_text, len(cols)),
        "standard_codes": standard,
        "lines": lines_out,
        "missing_key_lines": [k for k in KEY_LINES[template] if k not in found or found[k]["current"] is None],
        "checks": check_identities(template, {l["key"]: l["current"] for l in lines_out if l["current"] is not None},
                                   multiplier),
    }


def _infer_by_position(rows: list[dict[str, Any]], specs: list) -> None:
    """Dòng OCR đọc sai chữ ("Lợi nhuận Bộp", "Chl phí quán lỷ") không khớp tên: suy ra theo vị trí.

    Thứ tự dòng trong báo cáo cố định theo mã số chuẩn. Dòng chưa nhận ra nằm giữa hai dòng đã nhận ra nên chỉ có thể
    là chỉ tiêu có mã chuẩn nằm giữa hai mã đó (vd giữa "Giá vốn" 11 và "DT tài chính" 21 chỉ còn "Lợi nhuận gộp" 20).
    Chỉ nhận khi có đúng một ứng viên. Chỉ áp cho mẫu có mã chuẩn (DN)."""
    ordered = {s.key: int(s.code) for s in specs if s.code and s.code.isdigit()}
    if not ordered:
        return
    used = {r["spec"].key for r in rows if r["spec"]}
    for i, row in enumerate(rows):
        if row["spec"] or not row["values"]:
            continue
        before = next((ordered[r["spec"].key] for r in reversed(rows[:i]) if r["spec"] and r["spec"].key in ordered), -1)
        after = next((ordered[r["spec"].key] for r in rows[i + 1:] if r["spec"] and r["spec"].key in ordered), 100)
        candidates = [s for s in specs if s.key in ordered and before < ordered[s.key] < after and s.key not in used
                      and not s.per_share]
        # Mã in trên dòng không đáng tin khi báo cáo đánh số lệch chuẩn (FPT: DT tài chính = 22) -> chỉ nhận khi duy nhất
        pick = candidates[0] if len(candidates) == 1 else None
        if pick is not None:
            row["spec"] = pick
            used.add(pick.key)


def check_identities(template: str, values: dict[str, int], unit: int = 1, *, signed: bool = False) -> list[dict[str, Any]]:
    """unit: hệ số đơn vị của bảng - sai số làm tròn cho phép là vài đơn vị in trên báo cáo, không phải số tiền cố định.

    signed=True: số theo quy ước VCI - mọi khoản chi phí / thuế mang dấu âm, khoản được giảm mang dấu dương, nên
    kết quả = tổng đại số các thành phần (vd quý lỗ có thuế TNDN được hoàn: LNST = LNTT + thuế)."""
    results = []
    for label, target, terms, optional in IDENTITIES[template]:
        if target not in values or any(k not in values and k not in optional for _, k in terms):
            continue
        actual = values[target]
        tolerance = max(2 * unit, abs(actual) * 0.0005)
        # Hai quy ước trình bày: doanh nghiệp ghi chi phí số dương, ngân hàng ghi chi phí trong ngoặc (số âm)
        printed = sum(sign * values.get(k, 0) for sign, k in terms)
        absolute = sum(values.get(k, 0) if sign > 0 else -abs(values.get(k, 0)) for sign, k in terms)
        signed_tax = target == "net_profit_loss_after_tax" and values.get("business_income_tax_current", 0) < 0 and any(k == "business_income_tax_current" for _, k in terms)
        algebraic = sum(values.get(k, 0) for _, k in terms)
        if signed:
            expected = algebraic if abs(algebraic - actual) <= tolerance else absolute
        else:
            expected = (algebraic if signed_tax else
                        printed if abs(printed - actual) <= tolerance else absolute)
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
    expenses = {s.key for s in TEMPLATES[template] if s.key.endswith("expenses") or s.key in {
        "cost_of_sales", "sales_deductions", "provision_for_credit_losses", "business_income_tax_current",
        "business_income_tax_deferred", "general_and_admin_expenses", "general_and_administrative_expenses",
        "minority_interest", "minority_interests",  # VCI uses opposite allocation signs for NCI
        "expense_from_financial_activities", "operating_expense",  # CTCK: VCI ghi chi phí số âm, KBS / BCTC số dương
    }}
    out = []
    for line in lines:
        ref = reference.get(line["key"])
        if line["key"] not in allowed or ref is None or line["current"] is None:
            continue
        pdf_value, ref_value = float(line["current"]), float(ref)
        if line["key"] in expenses:
            pdf_value, ref_value = abs(pdf_value), abs(ref_value)
        if ref_value == 0 and line["key"].startswith("eps"):
            continue  # VCI để EPS = 0 với ngân hàng / CTCK
        diff = abs(pdf_value - ref_value)
        base = max(abs(ref_value), 1.0)
        out.append({
            "key": line["key"],
            "label": line["label"],
            "pdf": line["current"],
            "reference": float(ref),
            "diff_pct": round(diff / base * 100, 3),
            "match": diff <= max(1 if line["key"].startswith("eps") else 1_000_000, base * 0.001),
        })
    return out


# ====================================================================== Điều phối


def _rescale(line: dict, multiplier: int, source: str) -> None:
    """Quy đổi lại từ số gốc (raw) theo đơn vị kế thừa từ trang khác của cùng bảng."""
    for period in ("current", "previous"):
        raw = line.get("raw_" + period)
        line[period] = raw * multiplier if raw is not None else None
    line.update(unit_multiplier=multiplier, unit_confirmed=True, unit_source=source)


def merge_income_statements(income: dict, extra: dict) -> None:
    """Continue one table without mixing currencies or overwriting an already read value."""
    if income.get("unit_confirmed") and extra.get("unit_confirmed") and income["unit_multiplier"] != extra["unit_multiplier"]:
        income.setdefault("merge_warnings", []).append("Đơn vị khác nhau giữa các trang KQKD; chưa ghép số")
        return
    if income.get("period_basis", "UNKNOWN") != "UNKNOWN" and extra.get("period_basis", "UNKNOWN") not in ("UNKNOWN", income["period_basis"]):
        income.setdefault("merge_warnings", []).append("Kỳ của các cột khác nhau giữa các trang; chưa ghép số")
        return
    if not income.get("unit_confirmed") and extra.get("unit_confirmed"):
        income["unit_multiplier"] = extra["unit_multiplier"]
        income["unit_confirmed"] = True
        for line in income["lines"]:
            if not line["key"].startswith("eps"):
                _rescale(line, income["unit_multiplier"], "bảng liên trang")
    known = {l["key"]: l for l in income["lines"]}
    for line in extra["lines"]:
        if income.get("unit_confirmed") and not extra.get("unit_confirmed") and not line["key"].startswith("eps"):
            _rescale(line, income["unit_multiplier"], "bảng liên trang")
        old = known.get(line["key"])
        if old is None:
            income["lines"].append(line)
            known[line["key"]] = line
        elif old.get("current") is None:
            old.update(line)
        elif line.get("current") is not None and old["current"] != line["current"]:
            income.setdefault("merge_warnings", []).append("Một chỉ tiêu có số khác nhau giữa các trang; cần đối chiếu PDF")
    found = {l["key"] for l in income["lines"] if l.get("current") is not None}
    income["missing_key_lines"] = [k for k in KEY_LINES[income["template"]] if k not in found]
    income["checks"] = check_identities(income["template"], {l["key"]: l["current"] for l in income["lines"] if l.get("current") is not None},
                                        income["unit_multiplier"])


def mine_financial_statement(
    pdf_path: str | Path,
    assurance: str | None,
    reference: dict[str, float] | Callable[[str], dict[str, float] | None] | None = None,
    company_type: str | None = None,
    ocr: bool = True,
    progress: Callable[[str], None] | None = None,
    cache_dir: str | Path | None = None,
    *, force_ocr: bool = False, scan_all: bool = True,
) -> dict[str, Any]:
    """company_type: CT / NH / CK / BH (loại hình VCI) -> chọn mẫu B02 tương ứng.

    reference: số VCI, hoặc hàm period_basis -> số VCI cùng kỳ với cột đọc được.
    """
    reader = PdfReader(pdf_path, ocr=ocr, cache_dir=cache_dir, force_ocr=force_ocr)
    try:
        return _mine_financial_reader(reader, pdf_path, assurance, reference, company_type, progress, scan_all)
    finally:
        reader.close()


def _mine_financial_reader(reader, pdf_path, assurance, reference, company_type, progress, scan_all):
    say = progress or (lambda msg: logger.info(msg))
    pages = locate_pages(reader, scan_all=scan_all)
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
        for line in (income or {}).get("lines", []):
            line["page"] = pno + 1
        # Bảng dài nhiều trang: luôn đọc tiếp tối đa 2 trang nếu vẫn là KQKD (dòng bổ sung, EPS ở trang sau)
        nxt = pno + 1
        while income is not None and nxt < min(reader.page_count, pno + 3):
            next_title = unaccent(reader.title(nxt))
            if any(t in next_title for t in ("luu chuyen", "can doi", "von chu so huu", "thuyet minh bao cao")):
                break
            extra = parse_income_statement(reader.boxes(nxt), reader.text(nxt), template, min_lines=1)
            if extra:
                for line in extra["lines"]:
                    line["page"] = nxt + 1
                merge_income_statements(income, extra)
                income["last_page"] = nxt + 1
            nxt += 1
        if income is not None:
            income["page"] = pno + 1
            # Số tham chiếu phụ thuộc kỳ của cột đọc được (quý riêng / lũy kế) -> chọn sau khi đã parse bảng
            ref = reference(income.get("period_basis", "UNKNOWN")) if callable(reference) else reference
            income["reconciliation"] = compare_with_reference(income["lines"], ref, template)

    warnings = []
    if not pages["income"]:
        warnings.append(f"Không tìm thấy trang KQKD sau khi kiểm tra {reader.page_count if scan_all else min(reader.page_count, MAX_SCAN_PAGES)} trang")
    elif income is None:
        warnings.append(f"Không đọc được bảng KQKD theo mẫu {TEMPLATE_NAMES[template]}")
    else:
        warnings.extend(income.get("merge_warnings", []))
        if not income.get("unit_confirmed"):
            warnings.append("Chưa xác minh đơn vị tiền tệ; giữ số OCR gốc, chưa công bố số tiền quy đổi")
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
            cause = ("cần kiểm tra kỳ, phiên bản và PDF gốc dù các phép tính đang cân đối" if complete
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
