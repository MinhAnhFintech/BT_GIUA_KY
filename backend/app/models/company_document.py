from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Index, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.annual_report import ExtractionStatus
from app.models.base import Base, TimestampMixin


class CompanyDocument(TimestampMixin, Base):
    """Kho tài liệu PDF của doanh nghiệp (BCTC, BCTN, nghị quyết, báo cáo quản trị...) lấy từ CafeF.

    Mọi tài liệu đều được lưu danh mục; chỉ một số được tải về và bóc tách (status khác NULL).
    """

    __tablename__ = "company_documents"
    __table_args__ = (
        UniqueConstraint("stock_id", "url"),
        Index("ix_company_documents_stock_category_year", "stock_id", "category", "year"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("stocks.id", ondelete="CASCADE"), index=True)
    # FINANCIAL_STATEMENT | ANNUAL_REPORT | RESOLUTION_AGM | RESOLUTION_BOD | GOVERNANCE_REPORT | CHARTER | ...
    category: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(1000))
    period: Mapped[str | None] = mapped_column(String(20))  # "Q2/2026", "6T/2026", "2025"
    year: Mapped[int | None] = mapped_column(SmallInteger)
    quarter: Mapped[int | None] = mapped_column(SmallInteger)  # 1-4, 0 = năm, 6 = bán niên
    consolidated: Mapped[bool | None] = mapped_column(Boolean)
    assurance: Mapped[str | None] = mapped_column(String(10))  # AUDITED | REVIEWED
    published_on: Mapped[date | None] = mapped_column(Date)

    file_path: Mapped[str | None] = mapped_column(String(500))
    # NULL = chỉ có trong danh mục, chưa yêu cầu bóc tách
    status: Mapped[ExtractionStatus | None] = mapped_column(Enum(ExtractionStatus, native_enum=False, length=20))
    extracted_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    # Chỉ ẩn bảng phân tích; giữ nguyên PDF, kết quả OCR và trạng thái tác vụ.
    analysis_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
