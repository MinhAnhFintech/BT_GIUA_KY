"""Phân tích cảm xúc tin tức tiếng Việt: PhoBERT + luật cho tin công bố thông tin + từ điển tài chính.

Vì sao không dùng model trần:
- Model PhoBERT công khai (wonrax/phobert-base-vietnamese-sentiment) được fine-tune trên review thương mại
  điện tử. Với tin tài chính, model chỉ đúng 60-71%, không hơn việc đoán toàn bộ là NEUTRAL (68-73%).
  Lỗi điển hình: gắn POSITIVE cho tin "đại gia giàu thêm", gắn NEGATIVE cho "thay đổi địa chỉ chi nhánh".
- Tin công bố thông tin (nghị quyết, BCTC, giao dịch nội bộ) có cấu trúc cố định -> xử lý bằng luật.
- Tin báo chí: trộn xác suất của model với tín hiệu từ điển thuật ngữ tài chính
  (lãi/lỗ, mua/bán ròng, chống bán phá giá...), loại tín hiệu mà model review không học được.

Đánh giá trên 112 tin của 8 mã không dùng khi thiết kế (gán nhãn tay trước khi chạy):
độ chính xác 84% (model trần 71%), macro-F1 0.62 (model trần 0.56).

sentiment_score = P(tích cực) - P(tiêu cực), nằm trong [-1, 1]; dùng để tổng hợp theo mã.
"""

import logging
import re
import threading
from dataclasses import dataclass

from app.core.config import settings

logger = logging.getLogger(__name__)

LABELS = ("POSITIVE", "NEGATIVE", "NEUTRAL")
_MODEL_LABELS = {"POS": "POSITIVE", "NEG": "NEGATIVE", "NEU": "NEUTRAL"}

# Trọng số của model khi trộn với từ điển (phần còn lại là từ điển)
MODEL_WEIGHT = 0.5

# ------------------------------------------------------------------ Từ điển tài chính
# Viết thường, có dấu. Khớp theo ranh giới từ.
POSITIVE_TERMS = [
    "lãi tăng", "lợi nhuận tăng", "doanh thu tăng", "báo lãi", "lãi lớn", "lãi kỷ lục", "tăng trưởng",
    "kỷ lục", "vượt kế hoạch", "vượt kpi", "hoàn thành sớm", "vượt", "tăng trần", "tăng mạnh", "tăng vọt",
    "nổi sóng", "bứt phá", "khởi sắc", "phục hồi", "hồi phục", "mua ròng", "gom", "bắt đáy", "nâng sở hữu",
    "đăng ký mua", "đã mua", "cổ tức", "thưởng cổ phiếu", "hợp đồng mới", "trúng thầu", "bắt tay", "hợp tác",
    "ký kết", "mở rộng", "mở mới", "xóa nợ", "được cấp phép", "được phê duyệt", "tin vui", "tích cực",
    "lọt top", "dẫn đầu", "nâng hạng", "thu hút",
]
NEGATIVE_TERMS = [
    "lỗ", "thua lỗ", "báo lỗ", "lỗ ròng", "lãi giảm", "lợi nhuận giảm", "doanh thu giảm", "sụt giảm",
    "giảm mạnh", "lao dốc", "giảm sàn", "nằm sàn", "chất sàn", "bán ròng", "bán ra", "đăng ký bán", "đã bán",
    "thoái vốn", "tháo chạy", "call margin", "giải chấp", "phá sản", "nợ xấu", "chống bán phá giá", "cbpg",
    "khởi tố", "bắt giam", "truy tố", "vi phạm", "xử phạt", "bị phạt", "đình chỉ", "hủy niêm yết",
    "cảnh báo", "bị kiểm soát", "chậm trả", "mất thanh khoản", "nỗi lo", "lo ngại", "áp lực", "bốc hơi",
    "mất trắng", "thiệt hại", "sa thải", "đóng cửa", "gây sốc", "tin đồn",
]


def _compile(terms: list[str]) -> re.Pattern[str]:
    # Cụm dài trước để "thua lỗ" không bị đếm thêm lần nữa cho "lỗ"
    alternatives = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


_POS_RE = _compile(POSITIVE_TERMS)
_NEG_RE = _compile(NEGATIVE_TERMS)


# Phủ định ngay trước thuật ngữ: "không sa thải", "chưa có lãi", "bác bỏ tin đồn" -> bỏ qua tín hiệu đó
_NEGATION = re.compile(
    r"(?<!\w)(?:không|chưa|chẳng|chả|bác bỏ|bác|phủ nhận)\s+(?:hề\s+|có\s+|bị\s+|(?:thông\s+)?tin\s+(?:đồn\s+)?)?$"
)


def lexicon_hits(text: str) -> tuple[list[str], list[str]]:
    lowered = text.lower()

    def hits(pattern: re.Pattern[str]) -> list[str]:
        return [m.group(0) for m in pattern.finditer(lowered) if not _NEGATION.search(lowered[max(0, m.start() - 20) : m.start()])]

    return hits(_POS_RE), hits(_NEG_RE)


# ------------------------------------------------------------------ Luật cho tin công bố thông tin
_INSIDER_BUY = re.compile(r"(?<!\w)(đăng ký mua|đã mua|nâng sở hữu|mua lại .* cổ phiếu quỹ)(?!\w)", re.IGNORECASE)
_INSIDER_SELL = re.compile(r"(?<!\w)(đăng ký bán|đã bán|thoái vốn)(?!\w)", re.IGNORECASE)
_DISCLOSURE_NEG = re.compile(
    r"(?<!\w)(xử phạt|bị phạt|hủy niêm yết|cảnh báo|kiểm soát|đình chỉ|ý kiến ngoại trừ|từ chối đưa ra ý kiến|chậm nộp)(?!\w)",
    re.IGNORECASE,
)


def disclosure_rule(title: str) -> dict[str, float]:
    """Tin CBTT: mặc định trung lập; chỉ giao dịch nội bộ và chế tài mới mang tín hiệu rõ ràng."""
    if _DISCLOSURE_NEG.search(title):
        return {"POSITIVE": 0.0, "NEGATIVE": 0.8, "NEUTRAL": 0.2}
    if _INSIDER_SELL.search(title):
        return {"POSITIVE": 0.0, "NEGATIVE": 0.7, "NEUTRAL": 0.3}
    if _INSIDER_BUY.search(title):
        return {"POSITIVE": 0.7, "NEGATIVE": 0.0, "NEUTRAL": 0.3}
    return {"POSITIVE": 0.0, "NEGATIVE": 0.0, "NEUTRAL": 1.0}


def is_disclosure_title(title: str) -> bool:
    """Tiêu đề CBTT có dạng 'FPT: ...' (mã 3 ký tự + dấu hai chấm)."""
    return bool(re.match(r"^[A-Z0-9]{3}:\s", title))


# ------------------------------------------------------------------ Kết quả
@dataclass
class SentimentResult:
    label: str
    score: float  # P(pos) - P(neg) trong [-1, 1]
    probs: dict[str, float]
    method: str  # "rule" | "model+lexicon"
    positive_terms: list[str]
    negative_terms: list[str]


def combine(model_probs: dict[str, float], text: str) -> tuple[dict[str, float], list[str], list[str]]:
    pos, neg = lexicon_hits(text)
    if pos or neg:
        total = len(pos) + len(neg)
        lex = {"POSITIVE": len(pos) / total, "NEGATIVE": len(neg) / total, "NEUTRAL": 0.0}
    else:
        lex = {"POSITIVE": 0.0, "NEGATIVE": 0.0, "NEUTRAL": 1.0}
    probs = {k: MODEL_WEIGHT * model_probs.get(k, 0.0) + (1 - MODEL_WEIGHT) * lex[k] for k in LABELS}
    return probs, pos, neg


def _decide(probs: dict[str, float]) -> str:
    label = max(LABELS, key=lambda k: probs[k])
    # Phân vân (không nhãn nào đủ tự tin) -> trung lập
    if label != "NEUTRAL" and probs[label] < settings.SENTIMENT_MIN_CONFIDENCE:
        return "NEUTRAL"
    return label


class SentimentAnalyzer:
    """Nạp model một lần (lazy, thread-safe); CPU ~30 ms/tin với batch 16."""

    _instance: "SentimentAnalyzer | None" = None
    _lock = threading.Lock()

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.SENTIMENT_MODEL
        self._pipe = None

    @classmethod
    def get(cls) -> "SentimentAnalyzer":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def _pipeline(self):
        if self._pipe is None:
            from transformers import pipeline

            logger.info("Nạp model sentiment %s ...", self.model_name)
            self._pipe = pipeline("text-classification", model=self.model_name, device=-1, top_k=None)
        return self._pipe

    def model_probs(self, texts: list[str]) -> list[dict[str, float]]:
        if not texts:
            return []
        from pyvi import ViTokenizer  # PhoBERT được huấn luyện trên văn bản đã tách từ ("thị_trường")

        segmented = [ViTokenizer.tokenize(t) for t in texts]
        outputs = self._pipeline()(segmented, batch_size=16, truncation=True, max_length=256)
        return [{_MODEL_LABELS.get(o["label"], o["label"]): float(o["score"]) for o in out} for out in outputs]

    def analyze(self, items: list[tuple[str, str | None]]) -> list[SentimentResult]:
        """items: [(tiêu đề, tóm tắt | None)]."""
        results: list[SentimentResult | None] = [None] * len(items)
        to_model: list[int] = []
        for i, (title, _summary) in enumerate(items):
            if is_disclosure_title(title):
                probs = disclosure_rule(title)
                results[i] = SentimentResult(
                    _decide(probs), round(probs["POSITIVE"] - probs["NEGATIVE"], 4), probs, "rule", [], []
                )
            else:
                to_model.append(i)

        texts = [_join(*items[i]) for i in to_model]
        # Toàn tin CBTT -> không cần nạp model (~500 MB RAM)
        probs_list = self.model_probs(texts) if texts else []
        for i, text, mp in zip(to_model, texts, probs_list):
            probs, pos, neg = combine(mp, text)
            results[i] = SentimentResult(
                _decide(probs), round(probs["POSITIVE"] - probs["NEGATIVE"], 4), probs, "model+lexicon", pos, neg
            )
        return [r for r in results if r is not None]


def _join(title: str, summary: str | None) -> str:
    return f"{title}. {summary}" if summary else title


# ------------------------------------------------------------------ Từ khoá (word cloud)
# Từ ghép phổ biến nhưng không mang thông tin khi đọc tin của một mã cụ thể
KEYWORD_STOPWORDS = {
    "công_ty", "cổ_phần", "tập_đoàn", "doanh_nghiệp", "thông_báo", "nghị_quyết", "quyết_định", "cổ_phiếu",
    "thông_tin", "báo_cáo", "liên_quan", "người_nội_bộ", "nội_bộ", "giao_dịch", "trong_đó", "theo_đó",
    "bên_cạnh", "tuy_nhiên", "đồng_thời", "hiện_nay", "hiện_tại", "vừa_qua", "thời_gian", "thời_điểm",
    "cùng_kỳ", "vừa_có", "cho_biết", "trở_thành", "hơn_nữa", "đầu_tiên", "chính_thức", "dự_kiến", "khoảng",
    "nhà_đầu_tư", "chứng_khoán", "thị_trường", "việt_nam", "hội_đồng", "quản_trị", "tổng_giám_đốc",
    "chủ_tịch", "ngày", "năm", "việc", "những", "các", "được", "người", "mỗi", "nhiều", "đến", "như",
    "hoạt_động", "tiếp_tục", "lĩnh_vực", "khả_năng", "khẳng_định", "đăng_ký", "đơn_vị", "thực_hiện",
    "phát_triển", "sở_hữu", "triển_khai", "trước_đó", "sau_khi", "trong_khi", "gần_đây", "hàng_đầu",
    "lớn_nhất", "cụ_thể", "đáng_chú_ý", "ghi_nhận", "kết_quả", "mục_tiêu", "đại_diện", "chia_sẻ", "tỷ_đồng",
}


def extract_keywords(
    docs: list[tuple[str, float | None]], exclude: set[str] | None = None, top: int = 40
) -> list[dict[str, float | int | str]]:
    """Từ ghép tiếng Việt xuất hiện nhiều nhất + điểm sentiment trung bình của các tin chứa từ đó.

    docs: [(văn bản, sentiment_score)]. Chỉ lấy từ ghép (PyVi nối bằng '_') vì âm tiết đơn lẻ
    tiếng Việt hầu như không mang nghĩa ("tăng", "mới"...). Mỗi từ đếm tối đa 1 lần / tin.
    """
    from pyvi import ViTokenizer

    exclude = {e.lower() for e in (exclude or set())}
    counts: dict[str, int] = {}
    scores: dict[str, list[float]] = {}
    display: dict[str, str] = {}
    for text, score in docs:
        seen: set[str] = set()
        for token in ViTokenizer.tokenize(text).split():
            if "_" not in token or not any(ch.isalpha() for ch in token):
                continue
            key = token.lower().strip("_.,;:!?\"'()")
            if key in KEYWORD_STOPWORDS or key in exclude or any(part in exclude for part in key.split("_")):
                continue
            if key in seen or len(key) < 4:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
            if score is not None:
                scores.setdefault(key, []).append(score)
            # Giữ dạng viết hoa phổ biến cho tên riêng ("Trương_Gia_Bình")
            display.setdefault(key, token.strip("_.,;:!?\"'()"))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        {
            "term": display[key].replace("_", " "),
            "count": count,
            "score": round(sum(scores[key]) / len(scores[key]), 3) if scores.get(key) else 0.0,
        }
        for key, count in ranked
        if count >= 2
    ][:top]
