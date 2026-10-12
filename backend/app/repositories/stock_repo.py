from sqlalchemy import select

from app.models import Stock
from app.repositories.base import BaseRepository


class StockRepository(BaseRepository[Stock]):
    model = Stock

    def get_by_ticker(self, ticker: str) -> Stock | None:
        return self.db.scalars(select(Stock).where(Stock.ticker == ticker.upper())).first()
