from datetime import date, datetime
from typing import Any

from pydantic import BaseModel


class JobInfo(BaseModel):
    id: str
    name: str
    next_run_time: datetime | None
    last_report: dict[str, Any] | None = None


class TableStats(BaseModel):
    stocks: int
    stocks_vn30: int
    stock_prices: int
    priced_tickers: int
    latest_trade_date: date | None
    financial_ratios: int
    stock_news: int = 0
    annual_reports: int = 0


class SyncStatus(BaseModel):
    scheduler_running: bool
    jobs: list[JobInfo]
    tables: TableStats
