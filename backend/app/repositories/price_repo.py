from collections.abc import Sequence
from datetime import date

from sqlalchemy import select

from app.models import StockPrice
from app.repositories.base import BaseRepository


class PriceRepository(BaseRepository[StockPrice]):
    model = StockPrice

    def get_historical_prices(
        self,
        stock_id: int,
        limit: int | None = None,
        start: date | None = None,
        end: date | None = None,
    ) -> Sequence[StockPrice]:
        """Lịch sử giá theo thứ tự thời gian tăng dần; `limit` lấy N phiên gần nhất."""
        stmt = select(StockPrice).where(StockPrice.stock_id == stock_id)
        if start:
            stmt = stmt.where(StockPrice.trade_date >= start)
        if end:
            stmt = stmt.where(StockPrice.trade_date <= end)
        stmt = stmt.order_by(StockPrice.trade_date.desc())
        if limit:
            stmt = stmt.limit(limit)
        return list(reversed(self.db.scalars(stmt).all()))
