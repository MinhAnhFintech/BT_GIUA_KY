from fastapi import APIRouter, Depends
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import HealthStatus, StandardResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=StandardResponse[HealthStatus])
def health_check(db: Session = Depends(get_db)) -> StandardResponse[HealthStatus]:
    """Kiểm tra API còn sống, kết nối DB và danh sách bảng hiện có."""
    try:
        db.execute(text("SELECT 1"))
        tables = sorted(t for t in inspect(db.get_bind()).get_table_names() if t != "alembic_version")
        status = HealthStatus(api="ok", database="ok", tables=tables)
        return StandardResponse(data=status)
    except SQLAlchemyError as exc:
        status = HealthStatus(api="ok", database="error", tables=[])
        return StandardResponse(success=False, message=str(exc.__class__.__name__), data=status)
