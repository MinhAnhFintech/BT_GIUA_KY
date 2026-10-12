from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, Float, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.stock import Stock


class StockPrice(TimestampMixin, Base):
    """Dữ liệu giá OHLCV theo ngày. Đơn vị giá giữ nguyên theo nguồn vnstock (nghìn đồng)."""

    __tablename__ = "stock_prices"
    # Unique (stock_id, trade_date) cũng đóng vai trò index cho truy vấn lịch sử giá theo mã
    __table_args__ = (UniqueConstraint("stock_id", "trade_date"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("stocks.id", ondelete="CASCADE"))
    trade_date: Mapped[date] = mapped_column(Date)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger)

    stock: Mapped["Stock"] = relationship(back_populates="prices")
