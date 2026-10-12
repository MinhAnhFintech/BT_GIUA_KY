from collections.abc import Sequence

from sqlalchemy import select

from app.models import FinancialRatio
from app.repositories.base import BaseRepository


class FinancialRepository(BaseRepository[FinancialRatio]):
    model = FinancialRatio

    def get_periods(self, stock_id: int, *, quarterly: bool) -> Sequence[FinancialRatio]:
        """Các kỳ BCTC (năm hoặc quý) theo thứ tự thời gian tăng dần."""
        quarter_filter = FinancialRatio.quarter > 0 if quarterly else FinancialRatio.quarter == 0
        stmt = (
            select(FinancialRatio)
            .where(FinancialRatio.stock_id == stock_id, quarter_filter)
            .order_by(FinancialRatio.year, FinancialRatio.quarter)
        )
        return self.db.scalars(stmt).all()
