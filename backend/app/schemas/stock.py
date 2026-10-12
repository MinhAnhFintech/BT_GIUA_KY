"""Response models cho /stocks. Đơn vị: giá nghìn đồng; tiền tỷ đồng; tỷ lệ %; bội số lần."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

SignalType = Literal["bullish", "bearish", "neutral"]


class StockSearchItem(BaseModel):
    ticker: str
    company_name: str | None
    short_name: str | None
    exchange: str | None
    industry: str | None
    is_vn30: bool
    has_data: bool = Field(description="Đã có dữ liệu giá trong hệ thống")


class StockQuote(BaseModel):
    ticker: str
    short_name: str | None
    close: float | None
    change: float | None
    change_pct: float | None
    as_of: date | None


class ScreenerItem(BaseModel):
    ticker: str
    short_name: str | None
    industry: str | None
    close: float | None
    change_pct: float | None
    action: Literal["MUA", "NẮM GIỮ", "BÁN"]
    score: int
    confidence: Literal["CAO", "TRUNG BÌNH", "THẤP"]
    fundamental_score: int | None
    technical_score: int
    trend: Literal["UPTREND", "DOWNTREND", "SIDEWAYS"]
    valuation_method: str | None
    valuation_multiple: float | None
    valuation_percentile: float | None
    roe: float | None
    piotroski: str | None
    upside_low_pct: float | None


class FinancialPeriod(BaseModel):
    year: int
    quarter: int
    pe: float | None = None
    pb: float | None = None
    ps: float | None = None
    ev_ebitda: float | None = None
    eps: float | None = None
    bvps: float | None = None
    market_cap: float | None = None
    dividend_yield: float | None = None
    roe: float | None = None
    roa: float | None = None
    gross_margin: float | None = None
    net_margin: float | None = None
    asset_turnover: float | None = None
    debt_to_equity: float | None = None
    current_ratio: float | None = None
    quick_ratio: float | None = None
    revenue: float | None = None
    gross_profit: float | None = None
    net_income: float | None = None
    operating_cash_flow: float | None = None
    total_assets: float | None = None
    equity: float | None = None
    quality_warnings: list[str] = []


class StockInfo(BaseModel):
    ticker: str
    company_name: str | None
    short_name: str | None
    exchange: str | None
    industry: str | None
    company_type: str | None = Field(description="CT: thường, NH: ngân hàng, CK: chứng khoán, BH: bảo hiểm")
    is_vn30: bool
    listed_shares: int | None


# ------------------------------------------------------------------ chart


class PriceBar(BaseModel):
    time: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    ma20: float | None = None
    ma50: float | None = None
    ma200: float | None = None
    rsi14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None


class ChartDataResponse(BaseModel):
    ticker: str
    unit: str = "nghìn đồng (giá điều chỉnh)"
    count: int
    bars: list[PriceBar]


# ------------------------------------------------------------------ dashboard


class Signal(BaseModel):
    type: SignalType
    message: str


class PriceSnapshot(BaseModel):
    close: float | None
    change: float | None
    change_pct: float | None
    volume: int
    avg_volume_20d: float | None
    high_52w: float | None
    low_52w: float | None


class TechnicalIndicators(BaseModel):
    rsi14: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    ma20: float | None
    ma50: float | None
    ma200: float | None


class TechnicalAnalysis(BaseModel):
    as_of: date
    price: PriceSnapshot
    returns_pct: dict[str, float | None]
    risk: dict[str, float | None]
    indicators: TechnicalIndicators
    trend: Literal["UPTREND", "DOWNTREND", "SIDEWAYS"]
    signals: list[Signal]
    score: int = Field(ge=0, le=100)


class PiotroskiCriterion(BaseModel):
    key: str
    name: str
    passed: bool | None = Field(description="None = không đủ dữ liệu, không tính vào điểm")
    current: float | None
    previous: float | None


class Piotroski(BaseModel):
    fiscal_year: int
    compared_with: int
    variant: Literal["standard", "financial"]
    score: int
    max_score: int
    normalized_9: float | None
    rating: str | None
    criteria: list[PiotroskiCriterion]


class TtmMetrics(BaseModel):
    basis: str
    period: dict[str, int]
    revenue: float | None
    net_income: float | None
    revenue_growth_pct: float | None
    net_income_growth_pct: float | None
    roe: float | None
    roa: float | None
    gross_margin: float | None
    net_margin: float | None
    debt_to_equity: float | None
    current_ratio: float | None
    equity: float | None
    dividend_yield: float | None


class MultipleStats(BaseModel):
    current: float | None
    median: float | None
    p25: float | None
    p75: float | None
    min: float | None
    max: float | None
    percentile: float | None = Field(description="% số phiên trong lịch sử có bội số thấp hơn hiện tại")
    points: int


class ValuationPoint(BaseModel):
    date: date
    pe: float | None
    pb: float | None


class FairValue(BaseModel):
    """Giá (nghìn đồng) nếu bội số hiện tại quay về P25 / trung vị / P75 lịch sử - chỉ để tham khảo."""

    low: float | None
    base: float | None
    high: float | None
    upside_low_pct: float | None
    upside_base_pct: float | None


class Valuation(BaseModel):
    method: Literal["P/E", "P/B"]
    shares_outstanding: int
    market_cap: float | None
    earnings_ttm: float | None
    earnings_basis: str | None
    eps_ttm: float | None
    bvps: float | None
    pe: MultipleStats
    pb: MultipleStats
    primary_metric: Literal["pe", "pb"]
    current_price: float | None
    fair_value: FairValue | None
    history: list[ValuationPoint]


class FundamentalScore(BaseModel):
    components: dict[str, int | None]
    weights: dict[str, float]
    score: int | None


class FundamentalAnalysis(BaseModel):
    is_financial: bool
    piotroski: Piotroski | None
    ttm: TtmMetrics | None
    valuation: Valuation | None
    score: FundamentalScore
    rating: Literal["TÍCH CỰC", "TRUNG LẬP", "TIÊU CỰC"] | None
    signals: list[Signal]


class Recommendation(BaseModel):
    action: Literal["MUA", "NẮM GIỮ", "BÁN"]
    score: int
    confidence: Literal["CAO", "TRUNG BÌNH", "THẤP"]
    fundamental_score: int | None
    technical_score: int
    summary: str
    disclaimer: str


class DataQuality(BaseModel):
    price_as_of: date
    latest_financial_period: str | None
    warnings: list[str]


class DashboardResponse(BaseModel):
    stock: StockInfo
    technical: TechnicalAnalysis
    fundamental: FundamentalAnalysis
    recommendation: Recommendation
    risks: list[str]
    data_quality: DataQuality
    generated_at: datetime
