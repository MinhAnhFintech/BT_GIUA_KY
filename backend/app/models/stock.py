from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.annual_report import AnnualReport
    from app.models.financial_ratio import FinancialRatio
    from app.models.stock_news import StockNews
    from app.models.stock_price import StockPrice


class Stock(TimestampMixin, Base):
    """Danh mục mã cổ phiếu niêm yết (HOSE / HNX / UPCOM)."""

    __tablename__ = "stocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    company_name: Mapped[str | None] = mapped_column(String(255))
    short_name: Mapped[str | None] = mapped_column(String(255))
    exchange: Mapped[str | None] = mapped_column(String(10), index=True)
    industry: Mapped[str | None] = mapped_column(String(255), index=True)
    # Loại hình doanh nghiệp theo VCI: CT (thường), NH (ngân hàng), CK (chứng khoán), BH (bảo hiểm)
    company_type: Mapped[str | None] = mapped_column(String(10))
    listed_shares: Mapped[int | None] = mapped_column(BigInteger)
    is_vn30: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    prices: Mapped[list["StockPrice"]] = relationship(back_populates="stock", cascade="all, delete-orphan")
    financial_ratios: Mapped[list["FinancialRatio"]] = relationship(
        back_populates="stock", cascade="all, delete-orphan"
    )
    news: Mapped[list["StockNews"]] = relationship(back_populates="stock", cascade="all, delete-orphan")
    annual_reports: Mapped[list["AnnualReport"]] = relationship(
        back_populates="stock", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Stock {self.ticker}>"
