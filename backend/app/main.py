from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.scheduler import shutdown_scheduler, start_scheduler
from app.services.report_service import REPORT_DIR
from app.services.technical_service import warm_up as warm_up_indicators

setup_logging()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    warm_up_indicators()  # biên dịch JIT numba (~3s) trước khi nhận request đầu tiên
    if settings.SCHEDULER_ENABLED:
        start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.6.0",
    description="Hệ thống phân tích cơ hội đầu tư cổ phiếu và xuất báo cáo PDF tự động.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)

# File PDF báo cáo (Giai đoạn 6): /static/reports/<file>.pdf
REPORT_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=REPORT_DIR.parent), name="static")


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": settings.APP_NAME, "docs": "/docs"}
