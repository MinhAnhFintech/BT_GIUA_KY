import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import scheduler as sched
from app.core.database import SessionLocal, get_db
from app.models import AnnualReport, FinancialRatio, Stock, StockNews, StockPrice
from app.schemas import StandardResponse
from app.schemas.sync import JobInfo, SyncStatus, TableStats
from app.services.sync_service import DataSyncService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sync", tags=["sync"])


@router.get("/status", response_model=StandardResponse[SyncStatus])
def sync_status(db: Session = Depends(get_db)) -> StandardResponse[SyncStatus]:
    """Lịch chạy các job, kết quả lần chạy gần nhất và số dòng trong từng bảng."""
    jobs = [
        JobInfo(id=j.id, name=j.name, next_run_time=j.next_run_time, last_report=sched.last_reports.get(j.id))
        for j in sched.scheduler.get_jobs()
    ]
    tables = TableStats(
        stocks=db.scalar(select(func.count()).select_from(Stock)) or 0,
        stocks_vn30=db.scalar(select(func.count()).where(Stock.is_vn30.is_(True))) or 0,
        stock_prices=db.scalar(select(func.count()).select_from(StockPrice)) or 0,
        priced_tickers=db.scalar(select(func.count(func.distinct(StockPrice.stock_id)))) or 0,
        latest_trade_date=db.scalar(select(func.max(StockPrice.trade_date))),
        financial_ratios=db.scalar(select(func.count()).select_from(FinancialRatio)) or 0,
        stock_news=db.scalar(select(func.count()).select_from(StockNews)) or 0,
        annual_reports=db.scalar(select(func.count()).select_from(AnnualReport)) or 0,
    )
    return StandardResponse(data=SyncStatus(scheduler_running=sched.scheduler.running, jobs=jobs, tables=tables))


@router.post("/jobs/{job_id}/run", status_code=status.HTTP_202_ACCEPTED, response_model=StandardResponse[None])
def run_job(job_id: str) -> StandardResponse[None]:
    """Chạy ngay một job đã lên lịch (daily_prices, weekly_symbols, weekly_financials, news)."""
    if not sched.scheduler.running:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Scheduler đang tắt (SCHEDULER_ENABLED=false)")
    if not sched.run_job_now(job_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Không có job '{job_id}'")
    return StandardResponse(message=f"Đã kích hoạt job '{job_id}', xem tiến độ ở /sync/status hoặc logs/app.log")


def _sync_ticker_background(ticker: str) -> None:
    with SessionLocal() as db:
        result = DataSyncService(db).sync_ticker(ticker)
    sched.last_reports[f"ticker:{ticker}"] = result


@router.post("/stocks/{ticker}", status_code=status.HTTP_202_ACCEPTED, response_model=StandardResponse[None])
def sync_one_stock(ticker: str, background: BackgroundTasks) -> StandardResponse[None]:
    """Đồng bộ giá + BCTC + tin tức cho một mã bất kỳ ngoài rổ VN30 (mã sẽ được theo dõi định kỳ từ đó)."""
    ticker = ticker.strip().upper()
    if not ticker.isalnum() or len(ticker) > 10:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Mã cổ phiếu không hợp lệ")
    background.add_task(_sync_ticker_background, ticker)
    return StandardResponse(message=f"Đang đồng bộ {ticker} (~10-15 giây)")
