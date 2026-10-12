from collections.abc import Sequence
from datetime import date

from sqlalchemy import func, select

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

    def get_latest_quotes(self, stock_ids: Sequence[int]) -> dict[int, list[tuple[date, float]]]:
        """2 phiên gần nhất của mỗi mã (để tính thay đổi giá) trong một truy vấn."""
        if not stock_ids:
            return {}
        ranked = (
            select(
                StockPrice.stock_id,
                StockPrice.trade_date,
                StockPrice.close,
                func.row_number()
                .over(partition_by=StockPrice.stock_id, order_by=StockPrice.trade_date.desc())
                .label("rn"),
            )
            .where(StockPrice.stock_id.in_(stock_ids))
            .subquery()
        )
        rows = self.db.execute(
            select(ranked.c.stock_id, ranked.c.trade_date, ranked.c.close)
            .where(ranked.c.rn <= 2)
            .order_by(ranked.c.stock_id, ranked.c.trade_date.desc())
        )
        result: dict[int, list[tuple[date, float]]] = {}
        for stock_id, trade_date, close in rows:
            result.setdefault(stock_id, []).append((trade_date, close))
        return result
