"""Lập lịch ETL chạy nền bằng APScheduler, khởi động cùng FastAPI.

Lưu ý: chạy uvicorn với 1 worker; nhiều worker sẽ tạo nhiều scheduler chạy trùng job.
"""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from importlib.util import find_spec
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_ERROR, JobExecutionEvent
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import StockPrice
from app.services.document_service import DocumentService
from app.services.sync_service import DataSyncService, SyncReport

logger = logging.getLogger(__name__)
TZ = ZoneInfo(settings.TIMEZONE)

scheduler = BackgroundScheduler(
    timezone=TZ,
    job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600},
)

# Kết quả lần chạy gần nhất của từng job, phục vụ API /sync/status
last_reports: dict[str, dict[str, Any]] = {}


def _run(job_id: str, action: Callable[[DataSyncService], SyncReport]) -> None:
    logger.info("[scheduler] Bắt đầu job '%s'", job_id)
    with SessionLocal() as db:
        report = action(DataSyncService(db))
    last_reports[job_id] = {**report.as_dict(), "finished_at": datetime.now(TZ).isoformat()}
    logger.info(
        "[scheduler] Xong job '%s': %d mục, %d dòng, %d lỗi",
        job_id, report.processed, report.rows, len(report.failed),
    )


def sync_daily_prices() -> None:
    _run("daily_prices", lambda s: s.sync_prices())


def sync_weekly_symbols() -> None:
    _run("weekly_symbols", lambda s: s.sync_symbols())


def sync_weekly_financials() -> None:
    _run("weekly_financials", lambda s: s.sync_financials())


def sync_news() -> None:
    _run("news", lambda s: s.sync_news())


def sync_documents() -> None:
    _run("weekly_documents", lambda s: DocumentService(s.db).sync_catalog())


def mine_documents() -> None:
    _run("weekly_document_mining", lambda s: DocumentService(s.db).mine_targets())


JOBS: dict[str, dict[str, Any]] = {
    # Tin doanh nghiệp: trước phiên sáng, giữa trưa, sau đóng cửa và buổi tối
    "news": {
        "func": sync_news,
        "trigger": CronTrigger(hour="8,12,17,21", minute=0, timezone=TZ),
        "name": "Cào tin CafeF + chấm sentiment (08:00, 12:00, 17:00, 21:00)",
    },
    # Thị trường đóng cửa 14:45 -> 15:30 dữ liệu giá cuối ngày đã ổn định
    "daily_prices": {
        "func": sync_daily_prices,
        "trigger": CronTrigger(day_of_week="mon-fri", hour=15, minute=30, timezone=TZ),
        "name": "Sync giá đóng cửa (15:30 thứ 2-6)",
    },
    # Cập nhật danh sách mã / rổ VN30 trước khi sync BCTC
    "weekly_symbols": {
        "func": sync_weekly_symbols,
        "trigger": CronTrigger(day_of_week="sat", hour=7, minute=30, timezone=TZ),
        "name": "Sync danh sách mã (07:30 thứ 7)",
    },
    # Danh mục PDF (BCTC, BCTN, nghị quyết...): chỉ lấy link, nhẹ
    "weekly_documents": {
        "func": sync_documents,
        "trigger": CronTrigger(day_of_week="sat", hour=9, minute=0, timezone=TZ),
        "name": "Danh mục tài liệu PDF CafeF (09:00 thứ 7)",
    },
    "weekly_financials": {
        "func": sync_weekly_financials,
        "trigger": CronTrigger(day_of_week="sat", hour=8, minute=0, timezone=TZ),
        "name": "Sync BCTC & chỉ số tài chính (08:00 thứ 7)",
    },
}


# Bóc tách BCTC / BCTN (OCR, vài phút đến cả giờ mỗi tài liệu) mặc định KHÔNG tự chạy: người dùng tự chạy
# `python -m app.cli mine-docs` khi muốn. Bật lại bằng DOCUMENT_MINING_SCHEDULED=true trong .env
if settings.DOCUMENT_MINING_SCHEDULED:
    JOBS["weekly_document_mining"] = {
        "func": mine_documents,
        "trigger": CronTrigger(day_of_week="sat", hour=10, minute=0, timezone=TZ),
        "name": "Bóc tách BCTC / BCTN mới (10:00 thứ 7)",
    }


def _on_job_event(event: JobExecutionEvent) -> None:
    if event.exception:
        logger.error("[scheduler] Job '%s' lỗi: %s", event.job_id, event.exception)
        last_reports[event.job_id] = {"error": str(event.exception), "finished_at": datetime.now(TZ).isoformat()}


def _last_expected_session(now: datetime) -> date:
    """Phiên gần nhất lẽ ra đã có giá: hôm nay nếu là ngày thường và đã qua giờ sync 15:30, ngược lại ngày thường trước đó."""
    day = now.date()
    if day.weekday() >= 5 or (now.hour, now.minute) < (15, 30):
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def prices_are_stale() -> bool:
    """Backend tắt đúng giờ chạy job 15:30 thì giá phiên đó không bao giờ được nạp (job cron không bù lần lỡ
    khi chưa chạy) -> kiểm tra lúc khởi động. Ngày lễ chỉ gây một lần sync không có dòng mới."""
    with SessionLocal() as db:
        latest = db.scalar(select(func.max(StockPrice.trade_date)))
    return latest is None or latest < _last_expected_session(datetime.now(TZ))


def start_scheduler() -> None:
    if scheduler.running:
        return
    for job_id, spec in JOBS.items():
        scheduler.add_job(spec["func"], spec["trigger"], id=job_id, name=spec["name"], replace_existing=True)
    scheduler.add_listener(_on_job_event, EVENT_JOB_ERROR)
    try:
        if find_spec("vnstock") is None:
            logger.warning("[scheduler] Chưa cài vnstock -> không đồng bộ được giá / BCTC mới, dùng dữ liệu có sẵn trong DB")
        elif prices_are_stale():
            logger.info("[scheduler] Giá chưa có phiên gần nhất (backend tắt lúc 15:30?) -> sync bù ngay")
            scheduler.add_job(sync_daily_prices, id="catchup_prices", name="Sync bù giá khi khởi động",
                              next_run_time=datetime.now(TZ), replace_existing=True)
    except Exception:
        logger.exception("[scheduler] Không kiểm tra được độ mới của giá; bỏ qua sync bù")
    scheduler.start()
    for job in scheduler.get_jobs():
        logger.info("[scheduler] Đã lên lịch '%s' -> lần chạy kế tiếp %s", job.id, job.next_run_time)


def shutdown_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("[scheduler] Đã dừng")


def run_job_now(job_id: str) -> bool:
    """Kích hoạt job chạy ngay (vẫn qua scheduler nên tôn trọng max_instances=1)."""
    job = scheduler.get_job(job_id)
    if job is None:
        return False
    job.modify(next_run_time=datetime.now(TZ))
    return True
