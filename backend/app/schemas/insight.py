"""Response models cho /stocks/{ticker}/insights (Giai đoạn 5)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SentimentLabel = Literal["POSITIVE", "NEGATIVE", "NEUTRAL"]


class NewsItem(BaseModel):
    title: str
    summary: str | None
    url: str
    source: str | None
    published_at: datetime
    sentiment_label: SentimentLabel | None
    sentiment_score: float | None = Field(description="P(tích cực) - P(tiêu cực), trong [-1, 1]")
    is_disclosure: bool = Field(description="Tin công bố thông tin (nghị quyết, BCTC, giao dịch nội bộ...)")


class WeeklySentiment(BaseModel):
    week_start: str
    positive: int
    negative: int
    neutral: int
    average_score: float


class SentimentSummary(BaseModel):
    count: int
    positive: int
    negative: int
    neutral: int
    average_score: float | None
    tone: Literal["TÍCH CỰC", "TRUNG LẬP", "TIÊU CỰC"] | None
    weekly: list[WeeklySentiment]


class Keyword(BaseModel):
    term: str
    count: int = Field(description="Số tin có chứa từ khoá")
    score: float = Field(description="Sentiment trung bình của các tin chứa từ khoá")


class VisionItem(BaseModel):
    text: str
    page: int
    heading: str | None


class RiskItem(BaseModel):
    name: str
    description: str
    mitigations: list[str]
    page: int


class RevenuePlan(BaseModel):
    year: int
    unit: str
    page: int
    method: str
    revenue: float
    profit_before_tax: float | None = None
    revenue_prev: float | None = None
    profit_before_tax_prev: float | None = None
    revenue_growth_pct: float | None = None
    profit_before_tax_growth_pct: float | None = None
    revenue_growth_pct_reported: float | None = None
    profit_before_tax_growth_pct_reported: float | None = None
    verified: bool | None = Field(description="Tăng trưởng tự tính khớp % in trong báo cáo; null = không kiểm tra được")


class ThemeKeyword(BaseModel):
    keyword: str
    count: int


class ThemeExample(BaseModel):
    text: str
    page: int
    keyword: str
    ocr: bool = Field(description="Câu lấy từ trang scan đã OCR (có thể sai chính tả)")


class ThemeBreakdown(BaseModel):
    key: str
    label: str
    hits: int


class ThemeInsight(BaseModel):
    key: str
    label: str
    hits: int
    per_10k_words: float = Field(description="Số lần đề cập trên 10.000 từ, so sánh được giữa các năm / công ty")
    pages: int = Field(description="Số trang có đề cập")
    top_keywords: list[ThemeKeyword]
    fuzzy_hits: int = Field(description="Số lần khớp mờ (chỉ trên trang OCR)")
    examples: list[ThemeExample]
    breakdown: list[ThemeBreakdown] | None = None


class ThemeTrendPoint(BaseModel):
    year: int
    values: dict[str, float] = Field(description="key chủ đề -> số lần / 10.000 từ")


class AnnualReportInsight(BaseModel):
    year: int
    source_url: str | None
    page_count: int | None
    word_count: int | None = None
    ocr_pages: list[int] = Field(default_factory=list, description="Trang scan đã OCR (arminer + EasyOCR)")
    vision: list[VisionItem]
    risks: list[RiskItem]
    revenue_plan: RevenuePlan | None
    themes: list[ThemeInsight] = Field(default_factory=list)
    theme_trend: list[ThemeTrendPoint] = Field(default_factory=list, description="Mọi BCTN đã bóc tách, theo năm")
    warnings: list[str]
    extracted_at: datetime


class ModelInfo(BaseModel):
    name: str
    method: str
    holdout_accuracy: float
    baseline_accuracy: float


class InsightsResponse(BaseModel):
    ticker: str
    days: int
    sentiment: SentimentSummary
    highlights: list[NewsItem]
    news: list[NewsItem]
    keywords: list[Keyword]
    annual_report: AnnualReportInsight | None
    model: ModelInfo
