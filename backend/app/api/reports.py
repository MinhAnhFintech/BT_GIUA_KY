import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import ReportTask, TaskStatus
from app.schemas import StandardResponse
from app.schemas.report import ReportRequest, ReportTaskOut
from app.services.analysis_service import NoPriceDataError, StockAnalysisService, StockNotFoundError
from app.services.report_service import generate_report

router = APIRouter(prefix="/reports", tags=["reports"])


def _out(task: ReportTask, request: Request) -> ReportTaskOut:
    url = None
    if task.status == TaskStatus.COMPLETED and task.file_path:
        url = str(request.url_for("static", path=task.file_path))
    return ReportTaskOut(
        task_id=task.id, ticker=task.ticker, status=task.status.value, options=task.options, download_url=url,
        error_message=task.error_message, created_at=task.created_at, completed_at=task.completed_at,
    )


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED, response_model=StandardResponse[ReportTaskOut])
def generate(body: ReportRequest, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Tạo task PENDING và render PDF ở nền (BackgroundTasks). Theo dõi bằng GET /reports/tasks/{task_id}."""
    try:
        stock = StockAnalysisService(db).get_stock(body.ticker)
        StockAnalysisService(db).price_frame(stock, limit=1)  # phải có dữ liệu giá mới phân tích được
    except (StockNotFoundError, NoPriceDataError) as exc:
        code = "NO_PRICE_DATA" if isinstance(exc, NoPriceDataError) else "STOCK_NOT_FOUND"
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": code, "message": str(exc)}) from exc

    task = ReportTask(
        stock_id=stock.id,
        ticker=stock.ticker,
        options=body.model_dump(exclude={"ticker"}),
        status=TaskStatus.PENDING,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    background.add_task(generate_report, task.id)
    return StandardResponse(data=_out(task, request), message="Đang tạo báo cáo PDF")


@router.get("/tasks/{task_id}", response_model=StandardResponse[ReportTaskOut])
def task_status(task_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    """Trạng thái task: PENDING -> PROCESSING -> COMPLETED (kèm download_url) | FAILED (kèm error_message)."""
    task = db.get(ReportTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không có task này")
    return StandardResponse(data=_out(task, request))
