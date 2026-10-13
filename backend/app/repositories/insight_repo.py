from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models import AnnualReport, CompanyDocument, ExtractionStatus, StockNews
from app.repositories.base import BaseRepository


class InsightRepository(BaseRepository[StockNews]):
    """Tin tức (kèm sentiment) và báo cáo thường niên đã bóc tách."""

    model = StockNews

    # ------------------------------------------------------------ news

    def existing_news_urls(self, stock_id: int, urls: Sequence[str]) -> set[str]:
        if not urls:
            return set()
        stmt = select(StockNews.url).where(StockNews.stock_id == stock_id, StockNews.url.in_(list(urls)))
        return set(self.db.scalars(stmt))

    def upsert_news(self, stock_id: int, rows: Sequence[dict[str, Any]]) -> int:
        """Upsert theo (stock_id, url): chạy lại không tạo trùng, cập nhật sentiment nếu chấm lại."""
        if not rows:
            return 0
        stmt = pg_insert(StockNews).values([{**r, "stock_id": stock_id} for r in rows])
        update_cols = [c for c in rows[0] if c != "url"]
        stmt = stmt.on_conflict_do_update(
            index_elements=[StockNews.stock_id, StockNews.url],
            set_={**{c: stmt.excluded[c] for c in update_cols}, "updated_at": func.now()},
        )
        self.db.execute(stmt)
        return len(rows)

    def get_unscored_news(self, limit: int = 500) -> Sequence[StockNews]:
        stmt = select(StockNews).where(StockNews.sentiment_label.is_(None)).limit(limit)
        return self.db.scalars(stmt).all()

    def get_recent_news(self, stock_id: int, since: datetime | None = None, limit: int = 50) -> Sequence[StockNews]:
        stmt = select(StockNews).where(StockNews.stock_id == stock_id)
        if since is not None:
            stmt = stmt.where(StockNews.published_at >= since)
        stmt = stmt.order_by(StockNews.published_at.desc()).limit(limit)
        return self.db.scalars(stmt).all()

    # ------------------------------------------------------------ annual reports

    def get_annual_report(self, stock_id: int, year: int) -> AnnualReport | None:
        return self.db.scalars(
            select(AnnualReport).where(AnnualReport.stock_id == stock_id, AnnualReport.year == year)
        ).first()

    def get_completed_annual_reports(self, stock_id: int) -> Sequence[AnnualReport]:
        """Các BCTN đã bóc tách xong, năm cũ -> mới."""
        return self.db.scalars(
            select(AnnualReport)
            .where(AnnualReport.stock_id == stock_id, AnnualReport.status == ExtractionStatus.COMPLETED)
            .order_by(AnnualReport.year)
        ).all()

    # ------------------------------------------------------------ company documents

    def upsert_documents(self, stock_id: int, rows: Sequence[dict[str, Any]]) -> int:
        """Upsert danh mục theo (stock_id, url); không đụng tới kết quả bóc tách đã có."""
        if not rows:
            return 0
        meta_cols = ["category", "title", "period", "year", "quarter", "consolidated", "assurance", "published_on"]
        for i in range(0, len(rows), 500):
            stmt = pg_insert(CompanyDocument).values([{**r, "stock_id": stock_id} for r in rows[i : i + 500]])
            stmt = stmt.on_conflict_do_update(
                index_elements=[CompanyDocument.stock_id, CompanyDocument.url],
                set_={**{c: stmt.excluded[c] for c in meta_cols}, "updated_at": func.now()},
            )
            self.db.execute(stmt)
        return len(rows)

    def list_documents(self, stock_id: int, category: str | None = None) -> Sequence[CompanyDocument]:
        stmt = select(CompanyDocument).where(CompanyDocument.stock_id == stock_id)
        if category:
            stmt = stmt.where(CompanyDocument.category == category)
        stmt = stmt.order_by(
            CompanyDocument.year.desc().nulls_last(),
            CompanyDocument.quarter.desc().nulls_last(),
            CompanyDocument.published_on.desc().nulls_last(),
            CompanyDocument.id,
        )
        return self.db.scalars(stmt).all()

    def get_document(self, document_id: int) -> CompanyDocument | None:
        return self.db.get(CompanyDocument, document_id)

    def upsert_annual_report(self, stock_id: int, year: int, **values: Any) -> AnnualReport:
        report = self.get_annual_report(stock_id, year)
        if report is None:
            report = AnnualReport(stock_id=stock_id, year=year)
            self.db.add(report)
        for key, value in values.items():
            setattr(report, key, value)
        self.db.flush()
        return report
