from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models import FinancialRatio, Stock, StockPrice
from app.repositories.base import BaseRepository

CHUNK_SIZE = 1000


class StockRepository(BaseRepository[Stock]):
    model = Stock

    # ------------------------------------------------------------ stocks

    def get_by_ticker(self, ticker: str) -> Stock | None:
        return self.db.scalars(select(Stock).where(Stock.ticker == ticker.upper())).first()

    def get_by_tickers(self, tickers: Sequence[str]) -> Sequence[Stock]:
        return self.db.scalars(select(Stock).where(Stock.ticker.in_([t.upper() for t in tickers]))).all()

    def search_by_ticker(self, keyword: str, limit: int = 10) -> list[tuple[Stock, bool]]:
        """Tìm theo mã (khớp đầu) hoặc tên công ty (không phân biệt dấu tiếng Việt).

        Trả về (Stock, đã có dữ liệu giá hay chưa). Thứ tự: khớp mã tuyệt đối > mã bắt đầu bằng
        từ khoá > khớp tên; trong cùng nhóm ưu tiên VN30 rồi mã đã có dữ liệu.
        """
        def escape(text: str) -> str:
            return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

        kw = " ".join(keyword.split())
        words = [escape(w) for w in kw.lower().split(" ")]

        def name_match(column, word: str):
            name = func.unaccent(func.lower(func.coalesce(column, "")))
            return name.like(func.unaccent(f"%{word}%"), escape="\\")

        # Mỗi từ phải xuất hiện trong mã hoặc tên (không cần liền nhau): "ngan hang ngoai thuong" -> VCB
        word_filters = [
            Stock.ticker.like(f"{w.upper()}%", escape="\\")
            | name_match(Stock.company_name, w)
            | name_match(Stock.short_name, w)
            for w in words
        ]
        has_prices = select(StockPrice.id).where(StockPrice.stock_id == Stock.id).exists()
        rank = case(
            (Stock.ticker == kw.upper(), 0),
            (Stock.ticker.like(f"{escape(kw).upper()}%", escape="\\"), 1),
            else_=2,
        )
        stmt = (
            select(Stock, has_prices.label("has_data"))
            .where(Stock.is_active.is_(True), *word_filters)
            .order_by(rank, Stock.is_vn30.desc(), has_prices.desc(), Stock.ticker)
            .limit(limit)
        )
        return [(stock, bool(has_data)) for stock, has_data in self.db.execute(stmt)]

    def upsert_stocks(self, rows: Sequence[dict[str, Any]]) -> int:
        """Thêm mới / cập nhật danh mục mã theo ticker."""
        if not rows:
            return 0
        update_cols = [c for c in rows[0] if c != "ticker"]
        for chunk in _chunks(rows):
            stmt = pg_insert(Stock).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[Stock.ticker],
                set_={**{c: stmt.excluded[c] for c in update_cols}, "updated_at": func.now()},
            )
            self.db.execute(stmt)
        return len(rows)

    def deactivate_missing(self, active_tickers: Iterable[str]) -> int:
        """Đánh dấu không còn niêm yết các mã không xuất hiện trong danh sách mới nhất."""
        result = self.db.execute(
            update(Stock)
            .where(Stock.ticker.not_in(list(active_tickers)), Stock.is_active.is_(True))
            .values(is_active=False)
        )
        return result.rowcount or 0

    def get_tracked_tickers(self) -> list[str]:
        """Rổ cần đồng bộ định kỳ: VN30 + các mã đã từng được đồng bộ giá (theo yêu cầu người dùng)."""
        has_prices = select(StockPrice.stock_id).distinct()
        stmt = (
            select(Stock.ticker)
            .where(Stock.is_active.is_(True), (Stock.is_vn30.is_(True)) | Stock.id.in_(has_prices))
            .order_by(Stock.ticker)
        )
        return list(self.db.scalars(stmt))

    # ------------------------------------------------------------ prices

    def bulk_insert_prices(self, stock_id: int, rows: Sequence[dict[str, Any]]) -> int:
        """Upsert OHLCV theo (stock_id, trade_date): chạy lại nhiều lần không tạo bản ghi trùng."""
        if not rows:
            return 0
        for chunk in _chunks([{**r, "stock_id": stock_id} for r in rows]):
            stmt = pg_insert(StockPrice).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[StockPrice.stock_id, StockPrice.trade_date],
                set_={
                    **{c: stmt.excluded[c] for c in ("open", "high", "low", "close", "volume")},
                    "updated_at": func.now(),
                },
            )
            self.db.execute(stmt)
        return len(rows)

    def get_last_trade_date(self, stock_id: int) -> date | None:
        return self.db.scalar(select(func.max(StockPrice.trade_date)).where(StockPrice.stock_id == stock_id))

    def get_closes_since(self, stock_id: int, since: date) -> dict[date, float]:
        rows = self.db.execute(
            select(StockPrice.trade_date, StockPrice.close).where(
                StockPrice.stock_id == stock_id, StockPrice.trade_date >= since
            )
        )
        return {d: c for d, c in rows}

    def get_close_on_or_before(self, stock_id: int, on: date, max_days: int) -> tuple[date, float] | None:
        """Giá đóng cửa của phiên gần nhất <= `on`, không cũ hơn `max_days` ngày."""
        row = self.db.execute(
            select(StockPrice.trade_date, StockPrice.close)
            .where(
                StockPrice.stock_id == stock_id,
                StockPrice.trade_date <= on,
                StockPrice.trade_date >= on - timedelta(days=max_days),
            )
            .order_by(StockPrice.trade_date.desc())
            .limit(1)
        ).first()
        return (row[0], row[1]) if row else None

    # ------------------------------------------------------------ financials

    def upsert_financials(self, stock_id: int, records: Sequence[dict[str, Any]]) -> int:
        """Upsert chỉ số tài chính theo (stock_id, year, quarter)."""
        if not records:
            return 0
        update_cols = [c for c in records[0] if c not in ("year", "quarter")]
        for chunk in _chunks([{**r, "stock_id": stock_id} for r in records]):
            stmt = pg_insert(FinancialRatio).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[FinancialRatio.stock_id, FinancialRatio.year, FinancialRatio.quarter],
                set_={**{c: stmt.excluded[c] for c in update_cols}, "updated_at": func.now()},
            )
            self.db.execute(stmt)
        return len(records)


def _chunks(rows: Sequence[dict[str, Any]], size: int = CHUNK_SIZE) -> Iterable[list[dict[str, Any]]]:
    for i in range(0, len(rows), size):
        yield list(rows[i : i + size])
