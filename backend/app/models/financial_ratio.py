from typing import TYPE_CHECKING, Any

from sqlalchemy import Float, ForeignKey, SmallInteger, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.stock import Stock


class FinancialRatio(TimestampMixin, Base):
    """Chỉ số tài chính + số liệu BCTC gốc theo kỳ.

    quarter = 0 nghĩa là số liệu cả năm; 1..4 là theo quý (chỉ số tính theo 4 quý gần nhất - TTM).
    Các cột số liệu gốc (net_income, operating_cash_flow, ...) phục vụ tính Piotroski F-Score.
    Đơn vị: xem docstring app/services/transformers.py (tỷ đồng, đồng/cp, %, lần).
    """

    __tablename__ = "financial_ratios"
    __table_args__ = (UniqueConstraint("stock_id", "year", "quarter"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("stocks.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(SmallInteger)
    quarter: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")

    # --- Định giá ---
    pe: Mapped[float | None] = mapped_column(Float)
    pb: Mapped[float | None] = mapped_column(Float)
    ps: Mapped[float | None] = mapped_column(Float)
    ev_ebitda: Mapped[float | None] = mapped_column(Float)
    eps: Mapped[float | None] = mapped_column(Float)
    bvps: Mapped[float | None] = mapped_column(Float)
    market_cap: Mapped[float | None] = mapped_column(Float)
    dividend_yield: Mapped[float | None] = mapped_column(Float)

    # --- Hiệu quả & biên lợi nhuận ---
    roe: Mapped[float | None] = mapped_column(Float)
    roa: Mapped[float | None] = mapped_column(Float)
    gross_margin: Mapped[float | None] = mapped_column(Float)
    net_margin: Mapped[float | None] = mapped_column(Float)
    asset_turnover: Mapped[float | None] = mapped_column(Float)

    # --- Cơ cấu vốn & thanh khoản ---
    debt_to_equity: Mapped[float | None] = mapped_column(Float)
    current_ratio: Mapped[float | None] = mapped_column(Float)
    quick_ratio: Mapped[float | None] = mapped_column(Float)

    # --- Số liệu BCTC gốc (đơn vị: tỷ đồng) ---
    revenue: Mapped[float | None] = mapped_column(Float)
    gross_profit: Mapped[float | None] = mapped_column(Float)
    net_income: Mapped[float | None] = mapped_column(Float)
    operating_cash_flow: Mapped[float | None] = mapped_column(Float)
    total_assets: Mapped[float | None] = mapped_column(Float)
    current_assets: Mapped[float | None] = mapped_column(Float)
    current_liabilities: Mapped[float | None] = mapped_column(Float)
    long_term_debt: Mapped[float | None] = mapped_column(Float)
    equity: Mapped[float | None] = mapped_column(Float)
    shares_outstanding: Mapped[float | None] = mapped_column(Float)

    # Toàn bộ bản ghi gốc từ nguồn, để không mất trường nào chưa được map thành cột
    raw_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    stock: Mapped["Stock"] = relationship(back_populates="financial_ratios")
