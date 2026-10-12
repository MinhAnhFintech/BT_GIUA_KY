"""Public API contracts of the local research dashboard (spec module I).

Every timestamp is timezone-aware (shown in Asia/Ho_Chi_Minh); every error uses
ErrorResponse; list endpoints are paginated with Page. Score models refuse a number
without its status/reasons (principle: no silent score).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Status = Literal["COMPLETE", "PARTIAL_ANALYSIS", "INSUFFICIENT_DATA"]
JobStatus = Literal["pending", "running", "completed", "failed", "interrupted", "cancelled"]
TIMEZONE = "Asia/Ho_Chi_Minh"


# --- errors & pagination ---------------------------------------------------------------------


class ErrorBody(BaseModel):
    code: str = Field(description="Mã lỗi ổn định, ví dụ JOB_ALREADY_RUNNING")
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel):
    limit: int
    offset: int
    total: int
    next_offset: int | None


class ScoringConfigOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    weights: dict[str, float]
    disclaimer: str
    score_meaning: str


class MarginConfigOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    enabled: bool
    validation: str | None = None
    measure: str
    min_votes: int | None = None
    cap_score: float


class SectorConfigOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    volatile_margin: MarginConfigOut | None = None


class ConfigResponse(BaseModel):
    config_hash: str
    versions: dict[str, str]
    scoring: ScoringConfigOut
    sector_metrics: SectorConfigOut
    data_requirements: dict[str, Any]
    backtest: dict[str, Any]
    changelog: str | None = None


# --- jobs ------------------------------------------------------------------------------------


class JobAccepted(BaseModel):
    job_id: str
    kind: str
    status: Literal["accepted"]
    status_url: str
    cancel_url: str
    message: str


class JobInfo(BaseModel):
    job_id: str
    kind: str
    status: JobStatus
    stage: str | None = None
    progress: float | None = None
    cancel_requested: bool = False
    timing: dict[str, Any]
    error: str | None = None
    created_at: datetime
    finished_at: datetime | None = None


class JobResult(JobInfo):
    result: dict[str, Any] | None = None


class CancelResponse(BaseModel):
    job_id: str
    status: Literal["cancelled", "cancel_requested"]
    message: str


# --- health & freshness ------------------------------------------------------------------------


class HealthResponse(BaseModel):
    status: str
    timezone: str = TIMEZONE
    generated_at: datetime
    scoring_version: str
    config_hash: str
    config_versions: dict[str, str]
    api_key_present: bool
    writer: str | None = None
    active_jobs: list[JobInfo]
    data_mode: Literal["real", "demo"] = Field(
        description="demo = dữ liệu SYNTHETIC (mã giả, DB riêng), không phải dữ liệu thị trường"
    )


class ModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["real", "demo"]


class ModeResponse(BaseModel):
    mode: Literal["real", "demo"]
    label: str
    database: str = Field(description="Tên file DB đang dùng (không lộ đường dẫn)")
    provider_source: str


class DataFreshness(BaseModel):
    """How old the inputs of a run are; dates are VN trading/fiscal dates."""

    timezone: str = TIMEZONE
    known_at: datetime = Field(description="Mốc cắt: chỉ dữ liệu tải trước thời điểm này")
    as_of_date: date
    price_note: str = Field(description="Phiên giá mới nhất so với ngày phân tích, bằng lời")
    price_session_latest: date | None
    price_session_oldest: date | None = Field(description="Phiên cuối cũ nhất trong các mã")
    financial_period_latest: date | None
    financial_period_oldest: date | None
    news_checked_latest: datetime | None
    news_checked_oldest: datetime | None
    stale_price_symbols: list[str] = Field(
        description="Mã có phiên giá cuối trễ hơn price_stale_calendar_days"
    )


# --- VN30 membership --------------------------------------------------------------------------


class Constituent(BaseModel):
    symbol: str
    sector: str
    effective_from: date | None
    effective_to: date | None
    verified: bool
    source: str


class Coverage(BaseModel):
    verified_from: date | None = Field(description="VERIFIED_HISTORY từ vn30_changes.csv")
    verified_to: date | None
    observed_on: date
    observed_days: list[date] = Field(description="Các ngày có OBSERVED_SNAPSHOT")
    changes_file_sha256: str | None
    notes: list[str]


class ConstituentsResponse(BaseModel):
    date: date
    timezone: str = TIMEZONE
    verified: bool
    basis: Literal["OBSERVED_SNAPSHOT", "VERIFIED_HISTORY"] | None = None
    members: list[Constituent]
    coverage: Coverage | None
    reason: str | None = None


class MembershipBasis(BaseModel):
    basis: Literal["OBSERVED_SNAPSHOT", "VERIFIED_HISTORY"]
    day: date
    source: str


class ChangesImportResponse(BaseModel):
    rows: int
    sha256: str
    coverage: Coverage


# --- runs & scores -------------------------------------------------------------------------------


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbols: list[str] | None = Field(default=None, min_length=1, max_length=30)
    as_of_date: date | None = None
    config_version: str | None = Field(
        default=None,
        description="Phiên bản scoring/sector_metrics hoặc tiền tố config_hash (>= 8 ký tự)",
    )


class RunAccepted(JobAccepted):
    run_id: str
    as_of_date: date
    symbols: list[str]
    peer_universe_size: int
    config_hash: str


class RunStatus(JobInfo):
    run_id: str
    as_of_date: date | None = None
    config_hash: str | None = None


class RunSummary(BaseModel):
    run_id: str
    status: JobStatus
    as_of_date: date | None
    created_at: datetime
    finished_at: datetime | None
    config_hash: str | None
    result_hash: str | None
    main: int
    secondary: int
    format: Literal["v3", "legacy"] = Field(
        description="legacy = lưu trước giai đoạn 3, chỉ liệt kê, không đọc được kết quả"
    )


class RunsPage(BaseModel):
    items: list[RunSummary]
    page: Page


def _check_score_consistency(status: str, total: Any, reasons: list[str], parts: dict) -> None:
    """No number without its status, and no missing number without a reason."""
    if status == "COMPLETE":
        missing = [name for name, value in parts.items() if value is None]
        if total is None or missing:
            raise ValueError(f"COMPLETE requires total and every component (missing {missing})")
    else:
        if total is not None:
            raise ValueError(f"{status} must not carry a total score")
        if not reasons:
            raise ValueError(f"{status} requires at least one reason")


class ScoreRow(BaseModel):
    rank: int = 0
    symbol: str
    sector: str
    fa_score: float | None = None
    ta_score: float | None = None
    news_score: float | None = None
    total_score: float | None = None
    total_score_before_margin_cap: float | None = Field(
        default=None, description="S nếu không chặn đỉnh biên (luôn hiển thị cạnh S)"
    )
    rank_before_margin_cap: int | None = None
    status: Status
    reasons: list[str] = Field(default_factory=list)
    data_completeness: float = 0.0
    flags: list[str] = Field(default_factory=list)
    percentile: float | None = None
    tier: str | None = None
    sector_rank: int | None = None
    source: str | None = None
    as_of_date: date | None = None
    price_as_of: date | None = None
    financials_period: date | None = None
    news_cutoff: datetime | None = None

    @model_validator(mode="after")
    def no_silent_score(self) -> ScoreRow:
        if self.status != "COMPLETE" and self.total_score_before_margin_cap is not None:
            raise ValueError(f"{self.status} must not carry a score before the cap either")
        _check_score_consistency(
            self.status,
            self.total_score,
            self.reasons,
            {"FA": self.fa_score, "TA": self.ta_score, "NEWS": self.news_score},
        )
        return self


class RankingResponse(BaseModel):
    run_id: str
    as_of_date: date
    known_at: datetime
    timezone: str = TIMEZONE
    generated_at: datetime
    data_freshness: DataFreshness
    membership: MembershipBasis | None = Field(
        None, description="Căn cứ rổ VN30 của lần chạy (None: lần chạy trước khi có trường này)"
    )
    config_hash: str
    config_versions: dict[str, str]
    data_hash: str
    result_hash: str
    peer_universe: list[str]
    main_ranking: list[ScoreRow]
    secondary_ranking: list[ScoreRow]
    by_sector: dict[str, list[str]]
    timing: dict[str, float] = Field(default_factory=dict)
    disclaimer: str
    score_meaning: str


class StockAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    run_id: str
    as_of_date: date
    known_at: datetime
    timezone: str = TIMEZONE
    data_freshness: DataFreshness
    symbol: str
    sector: str
    status: Status
    total_score: float | None = None
    total_score_before_margin_cap: float | None = None
    fa_score: float | None = None
    fa_score_before_margin_cap: float | None = None
    ta_score: float | None = None
    news_score: float | None = None
    data_completeness: float
    flags: list[str]
    reasons: list[str]
    breakdown: dict[str, Any]
    last_price: dict[str, Any] | None
    provenance: dict[str, Any]
    config_hash: str
    data_hash: str
    disclaimer: str

    @model_validator(mode="after")
    def no_silent_score(self) -> StockAnalysisResponse:
        _check_score_consistency(
            self.status,
            self.total_score,
            self.reasons,
            {"FA": self.fa_score, "TA": self.ta_score, "NEWS": self.news_score},
        )
        for name in ("FA", "TA", "NEWS"):
            part = self.breakdown.get(name) or {}
            if part.get("score") is None and not part.get("reasons"):
                raise ValueError(f"{name} has no score and no reason")
        return self


class SensitivityResponse(BaseModel):
    run_id: str
    as_of_date: date
    base: str | None
    stocks: int | None
    sets: dict[str, Any]
    per_stock: dict[str, Any]
    note: str


class FinancialRow(BaseModel):
    statement: str
    metric: str
    period_end: date
    period_type: str
    value: float | None
    unit: str | None
    source: str
    fetched_at: datetime
    available_at: datetime


class FinancialsResponse(BaseModel):
    symbol: str
    run_id: str
    known_at: datetime
    timezone: str = TIMEZONE
    periods: list[date]
    items: list[FinancialRow]
    page: Page


class NewsItemOut(BaseModel):
    record_id: int | None
    title: str
    normalized_title: str | None = Field(
        None, description="Văn bản quy tắc từ khóa đã đọc khi có viết tắt được mở rộng"
    )
    url: str | None
    link_note: str | None
    published_at: datetime
    event_type: str
    direction: str
    sentiment_score: float
    confidence: float
    weight: float
    eligible: bool
    reason: str
    matched_terms: dict[str, list[str]]


class NewsResponse(BaseModel):
    symbol: str
    run_id: str
    known_at: datetime
    timezone: str = TIMEZONE
    window_days: int
    status: Status
    score: float | None
    flags: list[str]
    reasons: list[str]
    counts: dict[str, int]
    items: list[NewsItemOut]
    page: Page


class PriceResponse(BaseModel):
    symbol: str
    source: str
    price_unit: str
    volume_unit: str
    timezone: str = TIMEZONE
    start: date
    end: date
    known_at: datetime | None
    bars: list[dict[str, Any]]
    indicators: dict[str, Any] | None = Field(
        None, description="?indicators=true: chuỗi MA/RSI/MACD tính bằng mã chấm điểm"
    )


# --- reports, backtests, logs, quality ----------------------------------------------------------


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str | None = None


class ReportEntry(BaseModel):
    report_id: str
    kind: str
    symbol: str | None = None
    run_id: str | None = None
    created_at: datetime
    file_sha256: str
    download_url: str


class ReportsPage(BaseModel):
    items: list[ReportEntry]
    page: Page


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start_date: date | None = None
    end_date: date | None = None
    symbols: list[str] | None = Field(default=None, min_length=1, max_length=30)
    mode: str | None = None
    top_n: int | None = Field(default=None, ge=1, le=30)
    rebalance: str | None = None
    buy_fee: float | None = Field(default=None, ge=0, lt=1)
    sell_fee: float | None = Field(default=None, ge=0, lt=1)
    sell_tax: float | None = Field(default=None, ge=0, lt=1)
    slippage: float | None = Field(default=None, ge=0, lt=1)
    dataset: Literal["real", "synthetic"] = "real"
    relation: Literal["known", "random"] | None = None


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbols: list[str] | None = Field(default=None, min_length=1, max_length=30)
    resume: bool = False


class LogEntry(BaseModel):
    symbol: str | None
    stage: str
    status: str
    seconds: float
    message: str | None
    logged_at: datetime


class RunLogSummary(BaseModel):
    run_id: str
    kind: str
    status: str
    as_of_date: date
    symbols: int
    progress: float
    started_at: datetime
    finished_at: datetime | None
    seconds_by_stage: dict[str, float]
    entries: list[LogEntry]


class LogsResponse(BaseModel):
    timezone: str = TIMEZONE
    items: list[RunLogSummary]
    page: Page


class QualityIssue(BaseModel):
    symbol: str | None
    code: str
    detail: str
    severity: str
    as_of_date: date
    detected_at: datetime


class QualityResponse(BaseModel):
    items: list[QualityIssue]
    page: Page


# --- documents (stage 5) ----------------------------------------------------------------------


class DocumentOut(BaseModel):
    id: int
    symbol: str
    doc_type: str
    doc_type_label: str
    fiscal_year: int | None
    period: str | None
    title: str
    file_name: str
    pages: int
    size_bytes: int
    sha256: str
    source: str
    source_url: str | None
    license: str
    published_at: date | None
    available_at: date | None
    publication_inferred: bool
    text_status: str
    text_pages: int
    ocr_pages: int
    flags: list[str]
    created_at: datetime
    download_url: str


class SnippetPart(BaseModel):
    text: str
    match: bool


class DocumentHit(BaseModel):
    document_id: int
    symbol: str
    doc_type: str
    fiscal_year: int | None
    title: str
    page: int
    snippet: list[SnippetPart]
    rank: float


class DocumentListResponse(BaseModel):
    filters: dict[str, Any]
    documents: list[DocumentOut]
    hits: list[DocumentHit] | None = Field(None, description="Có khi truyền q")
    hits_total: int | None = None
    not_found_message: str | None = None
    page: Page


class CatalogYear(BaseModel):
    catalog_id: int
    fiscal_year: int | None
    size_bytes: int
    stored_document_id: int | None
    note: str | None


class CoverageRow(BaseModel):
    symbol: str
    status: str = Field(description="CO_TAI_LIEU | CHUA_CO")
    catalog: list[CatalogYear]
    stored: int
    stored_types: list[str]


class DocumentCoverageResponse(BaseModel):
    source: str
    doi: str
    license: str
    attribution: str
    index_imported_at: datetime | None
    index_sha256: str | None
    document_type_in_index: str
    symbols_total: int
    symbols_with_documents: int
    rows: list[CoverageRow]
    ocr: dict[str, Any]
    types: dict[str, str]
    limitations: list[str]


class FetchDocumentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    catalog_ids: list[int] = Field(min_length=1, max_length=30)


class SummarySentence(BaseModel):
    page: int
    text: str
    matched_terms: list[str]


class DocumentSummaryResponse(BaseModel):
    document_id: int
    topic: str | None
    terms: list[str]
    found: bool
    message: str
    method: str
    sentences: list[SummarySentence]
    citation: str


class DocumentPageResponse(BaseModel):
    document_id: int
    page: int
    pages: int
    method: str
    text: str
    citation: str
