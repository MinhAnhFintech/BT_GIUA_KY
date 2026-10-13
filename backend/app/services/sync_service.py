"""Điều phối ETL: Extract (vnstock_client) -> Transform (transformers) -> Load (StockRepository).

Mỗi mã được commit riêng: một mã lỗi không làm hỏng dữ liệu các mã khác.
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories import InsightRepository, StockRepository
from app.services import ai_service as ai
from app.services import news_client as news
from app.services import transformers as tf
from app.services import vnstock_client as vn

logger = logging.getLogger(__name__)

EXCHANGE_MAP = {"HSX": "HOSE", "HOSE": "HOSE", "HNX": "HNX", "UPCOM": "UPCOM"}


@dataclass
class SyncReport:
    job: str
    processed: int = 0
    rows: int = 0
    failed: dict[str, str] = field(default_factory=dict)
    warnings: dict[str, list[str]] = field(default_factory=dict)
    duration_s: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "job": self.job,
            "processed": self.processed,
            "rows": self.rows,
            "failed": self.failed,
            "warnings": self.warnings,
            "duration_s": round(self.duration_s, 1),
        }


class DataSyncService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = StockRepository(db)
        self.insights = InsightRepository(db)

    # ================================================================ 1. Danh sách mã

    def sync_symbols(self) -> SyncReport:
        report = SyncReport(job="symbols")
        started = time.monotonic()

        listing = vn.fetch_listing()
        industries = vn.fetch_industries()
        vn30 = set(vn.fetch_group("VN30"))

        stocks = listing[listing["type"].astype(str).str.upper() == "STOCK"].copy()
        stocks["exchange"] = stocks["exchange"].astype(str).str.upper().map(EXCHANGE_MAP)
        stocks = stocks[stocks["exchange"].notna()].drop_duplicates("symbol")

        industry_by_symbol = _industry_names(industries)
        rows = [
            {
                "ticker": str(r.symbol).upper(),
                "company_name": _clean(r.organ_name),
                "short_name": _clean(r.organ_short_name),
                "exchange": r.exchange,
                "industry": industry_by_symbol.get(str(r.symbol).upper()),
                "is_vn30": str(r.symbol).upper() in vn30,
                "is_active": True,
            }
            for r in stocks.itertuples(index=False)
        ]
        missing_vn30 = vn30 - {r["ticker"] for r in rows}
        if missing_vn30:
            report.warnings["VN30"] = [f"Mã VN30 không có trong danh sách niêm yết: {sorted(missing_vn30)}"]

        report.rows = self.repo.upsert_stocks(rows)
        deactivated = self.repo.deactivate_missing(r["ticker"] for r in rows)
        self.db.commit()

        report.processed = len(rows)
        report.duration_s = time.monotonic() - started
        by_exchange = stocks["exchange"].value_counts().to_dict()
        logger.info(
            "Sync danh sách mã: %d mã %s, VN30=%d, ngừng niêm yết=%d",
            len(rows), by_exchange, len(vn30 & {r["ticker"] for r in rows}), deactivated,
        )
        return report

    # ================================================================ 2. Giá OHLCV

    def sync_prices(self, tickers: list[str] | None = None) -> SyncReport:
        report = SyncReport(job="prices")
        started = time.monotonic()
        tickers = tickers or self.repo.get_tracked_tickers()
        logger.info("Sync giá cho %d mã", len(tickers))

        for ticker in tickers:
            try:
                count, warnings = self._sync_prices_one(ticker)
                report.rows += count
                report.processed += 1
                if warnings:
                    report.warnings[ticker] = warnings
            except Exception as exc:
                self.db.rollback()
                report.failed[ticker] = str(exc)
                logger.exception("Sync giá %s thất bại", ticker)

        report.duration_s = time.monotonic() - started
        logger.info(
            "Sync giá xong: %d/%d mã, %d dòng, lỗi=%s (%.0fs)",
            report.processed, len(tickers), report.rows, list(report.failed), report.duration_s,
        )
        return report

    def _sync_prices_one(self, ticker: str) -> tuple[int, list[str]]:
        stock = self._require_stock(ticker)
        today = date.today()
        history_start = date(today.year - settings.PRICE_HISTORY_YEARS, 1, 1)
        last = self.repo.get_last_trade_date(stock.id)

        start = max(history_start, last - timedelta(days=settings.PRICE_OVERLAP_DAYS)) if last else history_start
        df, source = vn.fetch_price_history(ticker, start, today)
        cleaned = tf.clean_prices(df, start, today)
        warnings = list(cleaned.warnings)

        # Nguồn trả giá điều chỉnh: khi có chia tách/cổ tức, toàn bộ giá quá khứ đổi -> tải lại từ đầu
        if last and tf.detect_price_adjustment(cleaned.rows, self.repo.get_closes_since(stock.id, start)):
            warnings.append("Phát hiện giá quá khứ bị điều chỉnh -> tải lại toàn bộ lịch sử")
            logger.info("%s: giá đã được điều chỉnh, tải lại từ %s", ticker, history_start)
            start = history_start
            df, source = vn.fetch_price_history(ticker, start, today)
            cleaned = tf.clean_prices(df, start, today)
            warnings += cleaned.warnings

        if source != vn.PRIMARY_SOURCE:
            warnings.append(f"Dùng nguồn dự phòng {source.upper()}")
        count = self.repo.bulk_insert_prices(stock.id, cleaned.rows)
        self.db.commit()
        logger.info("%s: %d phiên [%s -> %s] nguồn %s", ticker, count, start, today, source.upper())
        return count, warnings

    # ================================================================ 3. BCTC & chỉ số

    def sync_financials(self, tickers: list[str] | None = None) -> SyncReport:
        report = SyncReport(job="financials")
        started = time.monotonic()
        tickers = tickers or self.repo.get_tracked_tickers()
        logger.info("Sync BCTC/chỉ số cho %d mã", len(tickers))

        for ticker in tickers:
            try:
                count, warnings = self._sync_financials_one(ticker)
                report.rows += count
                report.processed += 1
                if warnings:
                    report.warnings[ticker] = warnings
            except Exception as exc:
                self.db.rollback()
                report.failed[ticker] = str(exc)
                logger.exception("Sync BCTC %s thất bại", ticker)

        report.duration_s = time.monotonic() - started
        logger.info(
            "Sync BCTC xong: %d/%d mã, %d kỳ, lỗi=%s (%.0fs)",
            report.processed, len(tickers), report.rows, list(report.failed), report.duration_s,
        )
        return report

    def _sync_financials_one(self, ticker: str) -> tuple[int, list[str]]:
        stock = self._require_stock(ticker)

        overview = vn.fetch_company_overview(ticker)
        current_shares = _current_shares(overview)
        if overview.get("com_type_code"):
            stock.company_type = str(overview["com_type_code"])
        if current_shares:
            stock.listed_shares = int(round(current_shares))

        annual = {k: tf.statement_to_periods(v) for k, v in vn.fetch_financial_statements(ticker, "year").items()}
        quarterly = {k: tf.statement_to_periods(v) for k, v in vn.fetch_financial_statements(ticker, "quarter").items()}
        annual_bases = tf.extract_bases(annual)
        quarter_bases = tf.extract_bases(quarterly)

        def price_lookup(on: date) -> tuple[date, float] | None:
            return self.repo.get_close_on_or_before(stock.id, on, tf.MAX_PRICE_STALENESS_DAYS)

        records = tf.build_financial_records(
            annual_bases, price_lookup=price_lookup, current_shares=current_shares, quarter_bases=quarter_bases
        ) + tf.build_financial_records(quarter_bases, price_lookup=price_lookup, current_shares=current_shares)

        count = self.repo.upsert_financials(stock.id, records)
        self.db.commit()

        warnings = [
            f"{r['year']}{'-Q' + str(r['quarter']) if r['quarter'] else ''}: {w}"
            for r in records
            for w in r["raw_data"]["quality_warnings"]
        ]
        if not current_shares:
            warnings.append("Không lấy được số CP lưu hành hiện tại, dùng số CP theo BCTC từng kỳ")
        logger.info(
            "%s: %d kỳ năm + %d kỳ quý, CP lưu hành=%s, cảnh báo=%d",
            ticker, len(annual_bases), len(quarter_bases), stock.listed_shares, len(warnings),
        )
        return count, warnings

    # ================================================================ 4. Tin tức + sentiment

    def sync_news(self, tickers: list[str] | None = None) -> SyncReport:
        """Cào tin CafeF, chỉ tải sapo và chấm sentiment cho tin chưa có trong DB."""
        report = SyncReport(job="news")
        started = time.monotonic()
        tickers = tickers or self.repo.get_tracked_tickers()
        logger.info("Sync tin tức cho %d mã", len(tickers))

        for ticker in tickers:
            try:
                count = self._sync_news_one(ticker)
                report.rows += count
                report.processed += 1
            except Exception as exc:
                self.db.rollback()
                report.failed[ticker] = str(exc)
                logger.exception("Sync tin %s thất bại", ticker)

        # Tin cũ chưa được chấm (vd model lỗi ở lần chạy trước)
        try:
            rescored = self._score_pending_news()
            if rescored:
                report.warnings["_rescored"] = [f"Chấm lại sentiment cho {rescored} tin còn thiếu"]
        except Exception as exc:
            self.db.rollback()
            report.failed["_rescore"] = str(exc)
            logger.exception("Chấm lại sentiment thất bại")

        report.duration_s = time.monotonic() - started
        logger.info(
            "Sync tin xong: %d/%d mã, %d tin mới, lỗi=%s (%.0fs)",
            report.processed, len(tickers), report.rows, list(report.failed), report.duration_s,
        )
        return report

    def _sync_news_one(self, ticker: str) -> int:
        stock = self._require_stock(ticker)
        fresh: list[news.NewsItem] = []
        seen: set[str] = set()
        for page in range(1, settings.NEWS_MAX_PAGES + 1):
            items = news.fetch_news_list(ticker, page_size=settings.NEWS_PAGE_SIZE, page=page)
            # Một bài có thể xuất hiện 2 lần (đăng lại) -> giữ bản đầu
            items = [i for i in items if not (i.url in seen or seen.add(i.url))]
            known = self.insights.existing_news_urls(stock.id, [i.url for i in items])
            fresh += [i for i in items if i.url not in known]
            # Chỉ lùi trang tiếp khi cả trang đều là tin mới (lần đầu sync hoặc lâu chưa chạy)
            if known or len(items) < settings.NEWS_PAGE_SIZE:
                break
        if not fresh:
            logger.info("%s: không có tin mới", ticker)
            return 0

        for item in fresh:
            if not item.is_disclosure:
                item.summary = news.fetch_summary(item.url)

        try:
            results = ai.SentimentAnalyzer.get().analyze([(i.title, i.summary) for i in fresh])
        except Exception:
            # Không chặn việc lưu tin: tin sẽ được chấm lại ở lần chạy sau
            logger.exception("%s: chấm sentiment lỗi, lưu tin chưa có nhãn", ticker)
            results = [None] * len(fresh)

        rows = [
            {
                "url": item.url[:1000],
                "title": item.title[:500],
                "summary": item.summary,
                "source": item.source,
                "published_at": item.published_at,
                "sentiment_label": result.label if result else None,
                "sentiment_score": result.score if result else None,
            }
            for item, result in zip(fresh, results)
        ]
        count = self.insights.upsert_news(stock.id, rows)
        self.db.commit()
        labels = [r["sentiment_label"] for r in rows]
        logger.info(
            "%s: %d tin mới (+%d / -%d / =%d)",
            ticker, count, labels.count("POSITIVE"), labels.count("NEGATIVE"), labels.count("NEUTRAL"),
        )
        return count

    def _score_pending_news(self) -> int:
        pending = self.insights.get_unscored_news()
        if not pending:
            return 0
        results = ai.SentimentAnalyzer.get().analyze([(n.title, n.summary) for n in pending])
        for row, result in zip(pending, results):
            row.sentiment_label = result.label
            row.sentiment_score = result.score
        self.db.commit()
        return len(pending)

    # ================================================================ Theo yêu cầu

    def sync_ticker(self, ticker: str) -> dict[str, Any]:
        """Đồng bộ đầy đủ 1 mã bất kỳ (giá trước, BCTC sau vì định giá cần giá)."""
        ticker = ticker.upper()
        if not self.repo.get_by_ticker(ticker):
            self.sync_symbols()
        prices = self.sync_prices([ticker])
        financials = self.sync_financials([ticker])
        news_report = self.sync_news([ticker])
        return {
            "ticker": ticker,
            "prices": prices.as_dict(),
            "financials": financials.as_dict(),
            "news": news_report.as_dict(),
        }

    def _require_stock(self, ticker: str):
        stock = self.repo.get_by_ticker(ticker)
        if stock is None:
            raise ValueError(f"Mã {ticker} chưa có trong bảng stocks - chạy sync danh sách mã trước")
        return stock


def _clean(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None


def _industry_names(industries: pd.DataFrame) -> dict[str, str]:
    """Tên ngành ICB cấp 3 (cụ thể nhất có ý nghĩa), không có thì lấy cấp 2."""
    result: dict[str, str] = {}
    if industries is None or industries.empty:
        return result
    for level in (2, 3):  # cấp 3 ghi đè cấp 2
        subset = industries[industries["icb_level"] == level]
        for r in subset.itertuples(index=False):
            if _clean(r.icb_name):
                result[str(r.symbol).upper()] = str(r.icb_name).strip()
    return result


def _current_shares(overview: dict[str, Any]) -> float | None:
    """Số CP lưu hành hiện tại = vốn hoá / giá hiện tại (VCI trả 2 giá trị issue_share khác nhau)."""
    market_cap = tf.to_float(overview.get("market_cap"))
    price = tf.to_float(overview.get("current_price"))
    if market_cap and price and price > 0:
        return market_cap / price
    return tf.to_float(overview.get("issue_share"))
