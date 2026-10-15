"""Response models cho /stocks/{ticker}/documents (kho tài liệu PDF + kết quả bóc tách BCTC)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Opinion = Literal["UNMODIFIED", "QUALIFIED", "ADVERSE", "DISCLAIMER", "NOT_AUDITED", "UNKNOWN"]
FiguresSource = Literal["PDF", "VCI", "KBS", "UNVERIFIED"]


class DocumentSummary(BaseModel):
    opinion: Opinion | None = None
    auditor: str | None = None
    net_revenue: float | None = Field(None, description="Doanh thu thuần / tổng thu nhập hoạt động (đồng)")
    net_profit: float | None = Field(None, description="Lợi nhuận sau thuế (đồng)")
    checks_ok: int | None = None
    checks_total: int | None = None
    matched: int | None = Field(None, description="Số chỉ tiêu khớp dữ liệu VCI")
    compared: int | None = None
    risks: int | None = None
    themes: int | None = None
    needs_review: bool = False
    figures_source: FiguresSource | None = None


class DocumentItem(BaseModel):
    id: int
    category: str
    category_label: str
    title: str
    url: str
    period: str | None
    year: int | None
    quarter: int | None = Field(description="1-4 quý, 0 năm, 6 bán niên")
    consolidated: bool | None
    assurance: Literal["AUDITED", "REVIEWED"] | None
    published_on: date | None
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"] | None = Field(
        description="NULL = chỉ có trong danh mục, chưa bóc tách"
    )
    error_message: str | None = None
    summary: DocumentSummary | None = None
    analysis_deleted_at: datetime | None = Field(None, description="Thời điểm chuyển bảng phân tích vào thùng rác chung")


class AuditResult(BaseModel):
    opinion: Opinion
    opinion_label: str
    auditor: str | None
    excerpt: str | None
    emphasis_of_matter: str | None = Field(description="Đoạn 'Vấn đề cần nhấn mạnh' của kiểm toán viên")
    pages: list[int]


class IncomeLine(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    key: str
    code: str | None
    label: str
    source_label: str = Field(description="Tên dòng đọc được trên báo cáo")
    printed_code: str | None
    current: float | None = Field(description="Kỳ này (đồng; EPS: đồng/cổ phiếu)")
    previous: float | None = Field(description="Cùng kỳ năm trước")


class IdentityCheck(BaseModel):
    formula: str
    ok: bool
    expected: float
    actual: float


class ReconciliationRow(BaseModel):
    key: str
    label: str
    pdf: float
    reference: float = Field(description="Số liệu hệ thống (VCI) cùng kỳ")
    diff_pct: float
    match: bool


class IncomeStatement(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    template: str
    template_name: str
    unit_multiplier: Literal[1, 1000, 1000000, 1000000000]
    unit_confirmed: bool | None = None
    period_basis: Literal["QUARTER", "CUMULATIVE", "UNKNOWN"] = "UNKNOWN"
    columns: int
    page: int
    last_page: int | None = None
    standard_codes: bool
    lines: list[IncomeLine]
    missing_key_lines: list[str]
    checks: list[IdentityCheck]
    reconciliation: list[ReconciliationRow] = []


class ExtractionQuality(BaseModel):
    basic_pass: bool = False
    needs_review: bool = True
    unit_confirmed: bool = False
    reasons: list[str] = Field(default_factory=list)


class FinancialExtraction(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    page_count: int
    ocr_pages: list[int]
    audit: AuditResult
    income_statement: IncomeStatement | None
    reference_note: str | None = None
    figures_source: FiguresSource | None = Field(
        None, description="Nguồn số tiền hiển thị: PDF (đã xác định đơn vị; xem quality/cảnh báo), VCI / KBS (nguồn thay thế), UNVERIFIED (chưa xác minh đơn vị)")
    figures_note: str | None = Field(None, description="Dòng ghi nguồn số liệu đang hiển thị")
    reference_source: Literal["VCI", "KBS"] | None = Field(None, description="Nguồn dùng để đối chiếu từng chỉ tiêu")
    warnings: list[str]
    quality: ExtractionQuality | None = None


class FinancialAnalysis(FinancialExtraction):
    document: DocumentItem


class DocumentAnalysisError(BaseModel):
    document_id: int
    title: str
    message: str


class DocumentsResponse(BaseModel):
    ticker: str
    counts: dict[str, int] = Field(description="Số tài liệu theo loại")
    items: list[DocumentItem]
    analyses: list[FinancialAnalysis] = Field(description="BCTC đã bóc tách (mới nhất trước)")
    analysis_errors: list[DocumentAnalysisError] = Field(default_factory=list)
    trashed_analyses: list[DocumentItem] = Field(default_factory=list, description="Bảng phân tích đã ẩn; có thể khôi phục mà không OCR lại")
