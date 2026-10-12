"""Local research API (spec module I).

VN30 membership, analysis runs, rankings, stock detail (analysis, prices, financials,
news), sensitivity, async PDF reports, backtests, logs and data quality.

* Long work runs as a persisted Job; one pending/running job per kind (in-process lock +
  partial unique index), cooperative cancel at symbol boundaries, unfinished jobs become
  ``interrupted`` on restart.
* Every error is ``{"error": {"code", "message", "details"}}``; every timestamp carries
  its offset and responses state the timezone; list endpoints are paginated.
* Listens on 127.0.0.1 only (``python -m backend.app.api``); Host header and CORS are
  restricted to the local dashboard.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path as PathLib
from threading import Lock
from time import perf_counter
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Form, Path, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.api.schemas import (
    TIMEZONE,
    BacktestRequest,
    CancelResponse,
    ChangesImportResponse,
    ConfigResponse,
    ConstituentsResponse,
    DocumentCoverageResponse,
    DocumentListResponse,
    DocumentOut,
    DocumentPageResponse,
    DocumentSummaryResponse,
    ErrorResponse,
    FetchDocumentsRequest,
    FinancialsResponse,
    HealthResponse,
    JobAccepted,
    JobResult,
    LogsResponse,
    ModeRequest,
    ModeResponse,
    NewsResponse,
    PriceResponse,
    QualityResponse,
    RankingResponse,
    RefreshRequest,
    ReportRequest,
    ReportsPage,
    RunAccepted,
    RunRequest,
    RunsPage,
    RunStatus,
    SensitivityResponse,
    StockAnalysisResponse,
)
from backend.app.core import clock
from backend.app.core import mode as data_mode
from backend.app.core.config import PROJECT_ROOT, Settings, load_settings
from backend.app.db.models import (
    AnalysisResult,
    AnalysisRun,
    DataQualityIssue,
    Job,
    ReportArtifact,
    Run,
    RunLog,
    Vn30Constituent,
)
from backend.app.db.session import initialize_database
from backend.app.jobs.control import JobCancelled, JobControl

load_dotenv(PROJECT_ROOT / ".env", override=False)
os.environ["VNSTOCK_DISABLE_AGENT_SETUP"] = "1"
os.environ["VNSTOCK_AGENT_TARGETS"] = "none"
engine = initialize_database(
    data_mode.demo_db_path() if data_mode.current() == data_mode.DEMO else None
)
logger = logging.getLogger(__name__)
job_lock = Lock()
VN = ZoneInfo(TIMEZONE)
ACTIVE = ("pending", "running")
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "::1"]


def allowed_hosts() -> set[str]:
    """Loopback names plus VN30_ALLOWED_HOSTS (comma list), e.g. a Docker or machine name."""
    extra = os.environ.get("VN30_ALLOWED_HOSTS", "")
    return {*ALLOWED_HOSTS, *(h.strip().lower() for h in extra.split(",") if h.strip())}


ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
# Kinds whose operation calls JobControl.checkpoint between units of work.
CANCELLABLE_WHILE_RUNNING = {"analysis", "refresh", "documents"}
CSV_MAX_BYTES = 64 * 1024
CSV_MAX_ROWS = 1000
UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
SYMBOL = r"^[A-Za-z][A-Za-z0-9]{2,4}$"


# --- errors -----------------------------------------------------------------------------------


class ApiError(Exception):
    """An expected failure with a stable code (see ErrorResponse)."""

    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def _error(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(json.loads(json.dumps(body, default=str)), status_code=status)


ERRORS = {
    400: ("BAD_REQUEST", "Yêu cầu không hợp lệ"),
    404: ("NOT_FOUND", "Không tìm thấy"),
    405: ("METHOD_NOT_ALLOWED", "Phương thức không được hỗ trợ"),
}


def error_responses(*codes: int) -> dict:
    return {code: {"model": ErrorResponse} for code in (*codes, 500)}


@asynccontextmanager
async def lifespan(application: FastAPI):
    """A local process cannot resume closures after restart; expose interrupted jobs."""
    from backend.app.jobs.ingest import mark_stale_runs_interrupted

    mark_interrupted(engine)
    mark_stale_runs_interrupted(engine)
    yield


def mark_interrupted(db) -> int:
    """Jobs left pending/running by a previous process can never finish: say so."""
    with Session(db) as session:
        jobs = session.scalars(select(Job).where(Job.status.in_(ACTIVE))).all()
        for job in jobs:
            job.status = "interrupted"
            job.error_code = "INTERRUPTED_ON_RESTART"
            job.finished_at = datetime.now(UTC)
        session.commit()
        return len(jobs)


app = FastAPI(
    title="VN30 Investment Opportunity Analyzer",
    version="4.0.0",
    lifespan=lifespan,
    description="API nghiên cứu nội bộ. Điểm là mức đáp ứng tiêu chí, không phải khuyến nghị.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    allow_credentials=False,
)


@app.middleware("http")
async def local_host_only(request: Request, call_next):
    """Reject other Host headers (DNS rebinding): the API serves the local machine only."""
    host = request.headers.get("host", "").rsplit(":", 1)[0].strip("[]").lower()
    if host not in allowed_hosts():
        return _error(400, "INVALID_HOST", "Chỉ phục vụ truy cập cục bộ", {"host": host[:100]})
    return await call_next(request)


@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError) -> JSONResponse:
    return _error(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")}
        for e in exc.errors()
    ]
    return _error(422, "VALIDATION_ERROR", "Dữ liệu yêu cầu không hợp lệ", details)


@app.exception_handler(ResponseValidationError)
async def contract_error(_: Request, exc: ResponseValidationError) -> JSONResponse:
    # A stored payload that breaks the public contract (e.g. a score without its status
    # or reason) is never returned.
    logger.error("response contract violation: %s", exc.errors()[:3])
    details = [{"loc": list(e.get("loc", ())), "msg": e.get("msg")} for e in exc.errors()[:5]]
    return _error(500, "RESPONSE_CONTRACT_VIOLATION", "Kết quả vi phạm hợp đồng API", details)


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, message = ERRORS.get(exc.status_code, ("HTTP_ERROR", "Lỗi HTTP"))
    return _error(exc.status_code, code, message)


@app.exception_handler(Exception)
async def internal_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error_type=%s", type(exc).__name__)
    return _error(500, "INTERNAL_ERROR", "Lỗi nội bộ", {"type": type(exc).__name__})


# --- helpers ----------------------------------------------------------------------------------


def today() -> date:
    return clock.today_vn()


def now_vn() -> datetime:
    return clock.now_vn()


def vn(value: datetime | str | None) -> datetime | None:
    """Timezone-aware VN time; stored naive datetimes are UTC."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(VN)


def clean(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str, ensure_ascii=False))


def page(total: int, limit: int, offset: int) -> dict:
    nxt = offset + limit
    return {
        "limit": limit,
        "offset": offset,
        "total": total,
        "next_offset": nxt if nxt < total else None,
    }


Limit = Annotated[int, Query(ge=1, le=100, description="Số phần tử mỗi trang")]
Offset = Annotated[int, Query(ge=0, description="Vị trí bắt đầu")]


def sector_map() -> dict[str, str]:
    return {s.symbol: s.sector for s in load_settings().universe.selected}


def config_versions(settings) -> dict[str, str]:
    return {
        "scoring": settings.scoring["version"],
        "sector_metrics": settings.sector_metrics["version"],
        "data_requirements": settings.data_requirements["version"],
        "universe": settings.universe.version,
    }


WRITER_KINDS = ("refresh", "vn30_refresh")


def _ensure_no_writer() -> None:
    """409 while another writer holds the lease or is queued (a pending job has no lease yet)."""
    from backend.app.db.locks import current_writer

    writer = current_writer(engine)
    if writer is not None:
        raise ApiError(
            409, "WRITER_BUSY", "Đang có tiến trình ghi dữ liệu", {"owner": writer.owner}
        )
    with Session(engine) as session:
        queued = session.scalar(
            select(Job).where(Job.kind.in_(WRITER_KINDS), Job.status.in_(ACTIVE))
        )
        if queued is not None:
            raise ApiError(
                409,
                "WRITER_BUSY",
                "Đang có tác vụ ghi dữ liệu chờ hoặc đang chạy",
                {"job_id": queued.id, "kind": queued.kind},
            )


# --- jobs -------------------------------------------------------------------------------------


def job_info(job: Job, include_result: bool = False) -> dict:
    timing = dict(job.timing or {})
    info = {
        "job_id": job.id,
        "kind": job.kind,
        "status": job.status,
        "stage": timing.pop("stage", None),
        "progress": timing.pop("progress", 1.0 if job.status == "completed" else None),
        "cancel_requested": bool(job.cancel_requested),
        "timing": timing,
        "error": job.error_code,
        "created_at": vn(job.created_at),
        "finished_at": vn(job.finished_at),
    }
    if include_result:
        info["result"] = job.result
    return info


def execute(job_id: str, operation: Any) -> None:
    start = perf_counter()
    with Session(engine) as session:
        job = session.get(Job, job_id)
        if job is None or job.status != "pending":  # cancelled before it started
            return
        job.status = "running"
        session.commit()
    try:
        result = clean(operation(JobControl(engine, job_id, run_id=job_id)))
        status, error = "completed", None
    except JobCancelled:
        result, status, error = None, "cancelled", "CANCELLED"
    except ApiError as exc:
        result, status, error = {"error": exc.message, "details": exc.details}, "failed", exc.code
    except Exception as exc:
        result, status = None, "failed"
        error = (
            "WRITER_BUSY"
            if type(exc).__name__ == "WriterBusyError"
            else getattr(exc, "code", None) or type(exc).__name__
        )
        logger.error("job=%s error_type=%s", job_id, type(exc).__name__)
    with Session(engine) as session:
        job = session.get(Job, job_id)
        job.status = status
        job.result = result
        job.error_code = error
        job.finished_at = datetime.now(UTC)
        job.timing = {**(job.timing or {}), "total_seconds": round(perf_counter() - start, 4)}
        session.commit()


def schedule(kind: str, tasks: BackgroundTasks, operation: Any, job_id: str | None = None) -> str:
    """Persist a pending job (one active per kind) and queue it after the response."""
    job_id = job_id or str(uuid.uuid4())
    with job_lock:
        try:
            with Session(engine) as session:
                active = session.scalar(select(Job).where(Job.kind == kind, Job.status.in_(ACTIVE)))
                if active is not None:
                    raise ApiError(
                        409,
                        "JOB_ALREADY_RUNNING",
                        "Tác vụ cùng loại đang chạy. Hãy chờ hoàn thành hoặc hủy.",
                        {"job_id": active.id, "kind": kind},
                    )
                session.add(
                    Job(
                        id=job_id,
                        kind=kind,
                        status="pending",
                        created_at=datetime.now(UTC),
                        timing={},
                        cancel_requested=False,
                    )
                )
                session.commit()
        except IntegrityError:
            # Another process inserted first: the partial unique index is the final guard.
            raise ApiError(
                409, "JOB_ALREADY_RUNNING", "Tác vụ cùng loại đang chạy.", {"kind": kind}
            ) from None
    tasks.add_task(execute, job_id, operation)
    return job_id


def accepted(job_id: str, kind: str) -> dict:
    return {
        "job_id": job_id,
        "kind": kind,
        "status": "accepted",
        "status_url": f"/api/jobs/{job_id}",
        "cancel_url": f"/api/jobs/{job_id}/cancel",
        "message": "Đã nhận tác vụ",
    }


JobId = Annotated[str, Path(min_length=1, max_length=36)]


@app.get("/api/jobs/{job_id}", response_model=JobResult, responses=error_responses(404))
def get_job(job_id: JobId) -> dict:
    with Session(engine) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise ApiError(404, "JOB_NOT_FOUND", "Không tìm thấy tác vụ", {"job_id": job_id})
        return job_info(job, include_result=True)


@app.post(
    "/api/jobs/{job_id}/cancel",
    response_model=CancelResponse,
    status_code=202,
    responses=error_responses(404, 409),
)
def cancel_job(job_id: JobId) -> dict:
    """Pending: cancelled at once. Running: stops at the next symbol boundary."""
    with job_lock, Session(engine) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise ApiError(404, "JOB_NOT_FOUND", "Không tìm thấy tác vụ", {"job_id": job_id})
        if job.status == "pending":
            job.status, job.error_code = "cancelled", "CANCELLED"
            job.finished_at = datetime.now(UTC)
            session.commit()
            return {"job_id": job_id, "status": "cancelled", "message": "Đã hủy trước khi chạy"}
        if job.status != "running":
            raise ApiError(409, "JOB_NOT_CANCELLABLE", "Tác vụ đã kết thúc", {"status": job.status})
        if job.kind not in CANCELLABLE_WHILE_RUNNING:
            raise ApiError(
                409,
                "CANCEL_NOT_SUPPORTED",
                "Loại tác vụ này không có điểm dừng an toàn khi đang chạy",
                {"kind": job.kind},
            )
        job.cancel_requested = True
        session.commit()
        return {
            "job_id": job_id,
            "status": "cancel_requested",
            "message": "Sẽ dừng ở ranh giới mã kế tiếp",
        }


# --- health & config --------------------------------------------------------------------------


@app.get("/api/health", response_model=HealthResponse)
def health() -> dict:
    from backend.app.db.locks import current_writer

    settings = load_settings()
    writer = current_writer(engine)
    with Session(engine) as session:
        jobs = session.scalars(
            select(Job).where(Job.status.in_(ACTIVE)).order_by(Job.created_at.desc())
        ).all()
        return {
            "status": "OK",
            "generated_at": now_vn(),
            "scoring_version": settings.scoring["version"],
            "config_hash": settings.config_hash,
            "config_versions": config_versions(settings),
            "api_key_present": bool(os.getenv("VNSTOCK_API_KEY")),
            "writer": writer.owner if writer else None,
            "active_jobs": [job_info(j) for j in jobs],
            "data_mode": data_mode.current(),
        }


MODE_LABELS = {
    "real": "Dữ liệu nghiên cứu (VCI, chỉ dùng nội bộ)",
    "demo": "DEMO: dữ liệu giả lập SYNTHETIC, mã giả, không phải dữ liệu thị trường",
}


def _mode_body() -> dict:
    return {
        "mode": data_mode.current(),
        "label": MODE_LABELS[data_mode.current()],
        "database": PathLib(engine.url.database).name,
        "provider_source": load_settings().sources["provider_source"],
    }


@app.get("/api/mode", response_model=ModeResponse)
def get_mode() -> dict:
    return _mode_body()


@app.post("/api/mode", response_model=ModeResponse, responses=error_responses(409))
def switch_mode(request: ModeRequest) -> dict:
    """Switch the whole process between the research DB and the SYNTHETIC demo DB.

    Refused while any job is pending/running or a writer holds the lease, so no job ever
    writes into the other database.
    """
    global engine
    from backend.app.data import store
    from backend.app.db.locks import current_writer

    if request.mode == data_mode.current():
        return _mode_body()
    with Session(engine) as session:
        active = session.scalars(select(Job).where(Job.status.in_(ACTIVE))).all()
    writer = current_writer(engine)
    if active or writer is not None:
        raise ApiError(
            409,
            "JOB_ACTIVE",
            "Đang có tác vụ chạy: chờ xong hoặc hủy rồi mới đổi chế độ dữ liệu",
            {"jobs": [j.id for j in active], "writer": writer.owner if writer else None},
        )
    path = data_mode.demo_db_path() if request.mode == "demo" else data_mode.real_db_path()
    new = initialize_database(path)
    old = engine
    data_mode.set_current(request.mode)
    engine = store.engine = new
    _PAYLOADS.clear()
    if old is not new:
        old.dispose()
    return _mode_body()


@app.get("/api/config", response_model=ConfigResponse)
def config() -> dict:
    """Configuration in force (principle 6) and the scoring changelog."""
    settings = load_settings()
    changelog = PROJECT_ROOT / "docs" / "CHANGELOG_SCORING.md"
    return {
        "config_hash": settings.config_hash,
        "versions": config_versions(settings),
        "scoring": settings.scoring,
        "sector_metrics": settings.sector_metrics,
        "data_requirements": settings.data_requirements,
        "backtest": settings.backtest,
        "changelog": changelog.read_text(encoding="utf-8") if changelog.exists() else None,
    }


# --- VN30 membership (principle 4) ------------------------------------------------------------


def basket(day: date):
    """VN30 members on ``day`` (observed that day or verified history), or 409 with the
    reason (never guessed from another day)."""
    from backend.app.data.universe import UniverseError, membership

    try:
        members = membership(engine, day)
    except UniverseError as exc:
        raise ApiError(
            409,
            "MEMBERSHIP_UNVERIFIED",
            "Thành phần VN30 tại ngày này chưa được xác minh",
            {
                "date": day,
                "reason": str(exc),
                "hint": "POST /api/vn30/refresh hoặc nhập vn30_changes.csv "
                "(POST /api/vn30/changes)",
            },
        ) from None
    if not members.symbols:
        raise ApiError(409, "MEMBERSHIP_UNVERIFIED", "Không có thành viên VN30 đã xác minh")
    return members


def _coverage(cov) -> dict | None:
    from backend.app.data.universe import observations

    if cov is None:
        return None
    return {
        "verified_from": cov.verified_from,
        "verified_to": cov.verified_to,
        "observed_on": cov.observed_on,
        "observed_days": [o.observed_on for o in observations(engine)],
        "changes_file_sha256": cov.changes_file_sha256,
        "notes": list(cov.notes or []),
    }


@app.get("/api/vn30/constituents", response_model=ConstituentsResponse)
def constituents(
    day: Annotated[date | None, Query(alias="date")] = None,
    include_unverified: bool = False,
) -> dict:
    from backend.app.data.universe import (
        OBSERVED_SNAPSHOT,
        UniverseError,
        coverage,
        members_at,
        membership,
    )

    day = day or today()
    cov = coverage(engine)
    sectors = sector_map()
    reason, basis, members = None, None, []
    try:
        found = membership(engine, day)
        basis = found.basis
    except UniverseError as exc:
        found, reason = None, str(exc)
    if found is not None and found.basis == OBSERVED_SNAPSHOT:
        members = [  # a snapshot is valid for its own day only
            {
                "symbol": symbol,
                "sector": sectors.get(symbol, "general"),
                "effective_from": day,
                "effective_to": day,
                "verified": True,
                "source": found.source,
            }
            for symbol in sorted(found.symbols)
        ]
    elif found is not None or (include_unverified and cov is not None):
        symbols = found.symbols if found else members_at(engine, day, verified_only=False)
        with Session(engine) as session:
            rows = session.scalars(
                select(Vn30Constituent).where(Vn30Constituent.symbol.in_(symbols))
            ).all()
        members = [
            {
                "symbol": r.symbol,
                "sector": sectors.get(r.symbol, "general"),
                "effective_from": None if r.effective_from == date.min else r.effective_from,
                "effective_to": r.effective_to,
                "verified": r.verified and found is not None,
                "source": r.source,
            }
            for r in sorted(rows, key=lambda r: r.symbol)
            if r.effective_from <= day and (r.effective_to is None or r.effective_to >= day)
        ]
    return {
        "date": day,
        "verified": found is not None,
        "basis": basis,
        "members": members,
        "coverage": _coverage(cov),
        "reason": reason,
    }


@app.post(
    "/api/vn30/refresh",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(409),
)
def vn30_refresh(background_tasks: BackgroundTasks) -> dict:
    """Observe today's list from the source and rebuild with data/vn30_changes.csv."""
    from backend.app.jobs.vn30 import refresh_membership

    _ensure_no_writer()

    def operation(control):
        control.checkpoint(0, 1, "vn30_observe")
        return clean(_coverage(refresh_membership(engine)))

    return accepted(schedule("vn30_refresh", background_tasks, operation), "vn30_refresh")


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _validated_csv(raw: bytes, content_type: str | None) -> str:
    if (content_type or "").split(";")[0].strip().lower() != "text/csv":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Chỉ nhận Content-Type: text/csv")
    if len(raw) > CSV_MAX_BYTES:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", "File quá lớn", {"max_bytes": CSV_MAX_BYTES})
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError(422, "INVALID_CSV", "File phải mã hóa UTF-8") from None
    if "\x00" in text:
        raise ApiError(422, "INVALID_CSV", "File chứa ký tự NUL")
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ApiError(422, "INVALID_CSV", "File rỗng")
    if len(lines) - 1 > CSV_MAX_ROWS:
        raise ApiError(422, "INVALID_CSV", "Quá nhiều dòng", {"max_rows": CSV_MAX_ROWS})
    import csv

    for number, row in enumerate(csv.reader(lines), start=1):
        for cell in row:
            if cell.startswith(FORMULA_START):
                raise ApiError(
                    422,
                    "INVALID_CSV",
                    "Ô bắt đầu bằng ký tự công thức (chống CSV injection)",
                    {"line": number, "cell": cell[:40]},
                )
    return text


@app.post(
    "/api/vn30/changes",
    response_model=ChangesImportResponse,
    responses=error_responses(409, 413, 415, 422),
    openapi_extra={
        "requestBody": {"required": True, "content": {"text/csv": {"schema": {"type": "string"}}}}
    },
)
async def vn30_changes(request: Request) -> dict:
    """Import the reviewed VN30 changes file (period, effective date, in/out, notice, verified)."""
    from backend.app.data.universe import UniverseError
    from backend.app.db.locks import WriterBusyError
    from backend.app.jobs.vn30 import CHANGES, import_changes

    text = _validated_csv(await request.body(), request.headers.get("content-type"))
    try:
        cov = import_changes(engine, text, CHANGES)
    except UniverseError as exc:
        raise ApiError(422, "INVALID_CSV", "File thay đổi rổ không hợp lệ", str(exc)) from None
    except WriterBusyError as exc:
        raise ApiError(
            409, "WRITER_BUSY", "Đang có tiến trình ghi dữ liệu", {"owner": exc.owner}
        ) from None
    return {
        "rows": len([line for line in text.splitlines() if line.strip()]) - 1,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "coverage": _coverage(cov),
    }


# --- data refresh -----------------------------------------------------------------------------


@app.post(
    "/api/data/refresh",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(409, 422),
)
def refresh(background_tasks: BackgroundTasks, request: RefreshRequest | None = None) -> dict:
    """Resumable ingestion; per-symbol stage timings land in run_logs (GET /api/logs)."""
    from backend.app.data.universe import UniverseError, coverage, members_at
    from backend.app.data.updater import DataUpdater
    from backend.app.jobs.ingest import resumable_run, run_refresh

    request = request or RefreshRequest()
    _ensure_no_writer()
    resume_from, day = None, today()
    if request.resume:
        previous = resumable_run(engine)
        if previous is None:
            raise ApiError(409, "NOTHING_TO_RESUME", "Không có lần tải nào cần tiếp tục")
        symbols, resume_from, day = previous.symbols, previous.id, previous.as_of_date
    elif request.symbols:
        symbols = sorted({s.strip().upper() for s in request.symbols})
        if bad := [s for s in symbols if not re.match(SYMBOL, s)]:
            raise ApiError(422, "VALIDATION_ERROR", "Mã không hợp lệ", {"symbols": bad})
    else:
        cov = coverage(engine)
        try:
            symbols = sorted(members_at(engine, cov.observed_on)) if cov else []
        except UniverseError:
            symbols = []
        symbols = symbols or sorted(sector_map())

    def operation(control):
        return run_refresh(
            engine,
            DataUpdater(),
            symbols,
            day,
            resume_from,
            on_symbol=lambda symbol, result, done, total: control.checkpoint(done, total, symbol),
        )

    return accepted(schedule("refresh", background_tasks, operation), "refresh")


# --- analysis runs ----------------------------------------------------------------------------


def _check_config_version(requested: str | None, settings) -> None:
    if not requested:
        return
    versions = set(config_versions(settings).values())
    if requested in versions or (
        len(requested) >= 8 and settings.config_hash.startswith(requested)
    ):
        return
    raise ApiError(
        409,
        "CONFIG_VERSION_MISMATCH",
        "Phiên bản cấu hình yêu cầu không còn hiệu lực; kết quả cũ vẫn xem được theo run_id",
        {
            "requested": requested,
            "current": settings.config_hash[:12],
            "versions": sorted(versions),
        },
    )


def analyze(
    control,
    run_id: str,
    symbols: list[str],
    peers: list[str],
    as_of: date,
    membership: dict | None = None,
) -> dict:
    """Score ``symbols`` against the full verified basket; persist run, results and logs."""
    from backend.app.analysis.service import analyze_cached

    settings = load_settings()
    sectors = sector_map()
    started = datetime.now(UTC)
    with Session(engine) as session:
        session.add(
            Run(
                id=run_id,
                kind="analysis",
                as_of_date=as_of,
                symbols=symbols,
                status="running",
                progress=0,
                config_hash=settings.config_hash,
                started_at=started,
            )
        )
        session.commit()
    status = "failed"
    try:
        result = analyze_cached(
            [{"symbol": s, "sector": sectors.get(s, "general")} for s in peers],
            as_of,
            settings,
            report_symbols=set(symbols),
            progress=lambda done, total, stage: control.checkpoint(done, total, stage),
        )
        result = clean(result)
        unmapped = {s for s in symbols if s not in sectors}
        for row in [*result["stocks"], *result["main_ranking"], *result["secondary_ranking"]]:
            if row["symbol"] in unmapped and "SECTOR_UNMAPPED" not in row["flags"]:
                row["flags"] = sorted([*row["flags"], "SECTOR_UNMAPPED"])
        result["run_id"] = run_id
        result["membership"] = membership
        full_ids = {
            s["symbol"]: {
                k: s["provenance"].get(k)
                for k in ("price_ids", "fundamental_ids", "news_ids", "news_check_id")
            }
            for s in result["stocks"]
        }
        _slim(result)
        persist_started = perf_counter()
        with Session(engine) as session:
            session.add(
                AnalysisRun(
                    id=run_id,
                    as_of_date=as_of,
                    created_at=started,
                    scoring_version=settings.scoring["version"],
                    config_hash=settings.config_hash,
                    data_hash=result["data_hash"],
                    input_record_ids=full_ids,
                    config_snapshot=settings.model_dump(mode="json"),
                )
            )
            session.flush()
            for row in result["stocks"]:
                session.add(
                    AnalysisResult(
                        run_id=run_id,
                        symbol=row["symbol"],
                        fa=row.get("fa_score"),
                        ta=row.get("ta_score"),
                        news=row.get("news_score"),
                        total_score=row.get("total_score"),
                        status=row["status"],
                        reasons=row.get("reasons", []),
                        breakdown=row.get("breakdown", {}),
                    )
                )
            stages = {**result["timing"], "persist": perf_counter() - persist_started}
            for stage, seconds in stages.items():
                session.add(
                    RunLog(
                        run_id=run_id,
                        symbol=None,
                        stage=stage,
                        status="OK",
                        seconds=round(float(seconds), 4),
                        logged_at=datetime.now(UTC),
                    )
                )
            session.commit()
        result["timing"] = {k: round(float(v), 4) for k, v in stages.items()}
        status = "completed"
        return result
    except JobCancelled:
        status = "cancelled"
        raise
    finally:
        with Session(engine) as session:
            run = session.get(Run, run_id)
            run.status = status
            run.progress = 1 if status == "completed" else run.progress
            run.finished_at = datetime.now(UTC)
            session.commit()


@app.post(
    "/api/runs",
    status_code=202,
    response_model=RunAccepted,
    responses=error_responses(409, 422),
)
def create_run(background_tasks: BackgroundTasks, request: RunRequest | None = None) -> dict:
    """Analyse 1–30 verified VN30 members at ``as_of_date``; FA peers are the full basket."""
    request = request or RunRequest()
    settings = load_settings()
    _check_config_version(request.config_version, settings)
    day = request.as_of_date or today()
    if day > today():
        raise ApiError(422, "INVALID_DATE", "Ngày phân tích ở tương lai", {"as_of_date": day})
    found = basket(day)
    peers = sorted(found.symbols)
    basis = {"basis": found.basis, "day": day, "source": found.source}
    symbols = [s.strip().upper() for s in request.symbols] if request.symbols else peers
    if len(set(symbols)) != len(symbols):
        raise ApiError(422, "VALIDATION_ERROR", "Có mã trùng", {"symbols": symbols})
    limits = settings.universe
    if not limits.min_symbols <= len(symbols) <= limits.max_symbols:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Chọn {limits.min_symbols}–{limits.max_symbols} mã",
            {"count": len(symbols)},
        )
    if outside := sorted(set(symbols) - set(peers)):
        raise ApiError(
            422,
            "SYMBOL_NOT_IN_VN30",
            "Mã không thuộc VN30 đã xác minh tại ngày phân tích",
            {"symbols": outside, "as_of_date": day},
        )
    run_id = str(uuid.uuid4())
    schedule(
        "analysis",
        background_tasks,
        lambda control: analyze(control, run_id, symbols, peers, day, clean(basis)),
        run_id,
    )
    return {
        **accepted(run_id, "analysis"),
        "status_url": f"/api/runs/{run_id}/status",
        "cancel_url": f"/api/runs/{run_id}/cancel",
        "run_id": run_id,
        "as_of_date": day,
        "symbols": symbols,
        "peer_universe_size": len(peers),
        "config_hash": settings.config_hash,
    }


RunId = Annotated[str, Path(pattern=UUID, description="run_id (UUID)")]


@app.get("/api/runs/{run_id}/status", response_model=RunStatus, responses=error_responses(404))
def run_status(run_id: RunId) -> dict:
    with Session(engine) as session:
        job = session.get(Job, run_id)
        run = session.get(Run, run_id)
        if job is None or job.kind != "analysis":
            raise ApiError(404, "RUN_NOT_FOUND", "Không tìm thấy lần chạy", {"run_id": run_id})
        info = job_info(job)
        if run is not None and info["progress"] is None:
            info["progress"] = float(run.progress)
        return {
            **info,
            "run_id": run_id,
            "as_of_date": run.as_of_date if run else None,
            "config_hash": run.config_hash if run else None,
        }


@app.post(
    "/api/runs/{run_id}/cancel",
    response_model=CancelResponse,
    status_code=202,
    responses=error_responses(404, 409),
)
def cancel_run(run_id: RunId) -> dict:
    return cancel_job(run_id)


@app.get("/api/runs", response_model=RunsPage)
def list_runs(limit: Limit = 20, offset: Offset = 0) -> dict:
    with Session(engine) as session:
        total = session.scalar(select(func.count()).where(Job.kind == "analysis"))

        rows = session.execute(
            select(Job.id, Job.status, Job.created_at, Job.finished_at)
            .where(Job.kind == "analysis")
            .order_by(Job.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        items = []
        for job_id, status, created, finished in rows:
            run = session.get(Run, job_id)
            record = session.get(AnalysisRun, job_id)
            counts = (None, 0, 0)
            if run is not None and status == "completed":  # slim stage-3 payload: cheap
                field = lambda path: func.json_extract(Job.result, path)  # noqa: E731
                counts = session.execute(
                    select(
                        field("$.result_hash"),
                        func.json_array_length(field("$.main_ranking")),
                        func.json_array_length(field("$.secondary_ranking")),
                    ).where(Job.id == job_id)
                ).one()
            items.append(
                {
                    "run_id": job_id,
                    "status": status,
                    "as_of_date": run.as_of_date
                    if run
                    else (record.as_of_date if record else None),
                    "created_at": vn(created),
                    "finished_at": vn(finished),
                    "config_hash": (run or record).config_hash if (run or record) else None,
                    "result_hash": counts[0],
                    "main": counts[1] or 0,
                    "secondary": counts[2] or 0,
                    "format": "v3" if run is not None else "legacy",
                }
            )
        return {"items": items, "page": page(total, limit, offset)}


def _slim(result: dict) -> None:
    """Keep the stored run payload small (it is read on every ranking request).

    Full input record ids stay in analysis_runs.input_record_ids (?include_ids=true);
    statement rows are served from the DB by /financials and the PDF, as known at the
    run's cutoff. Hashes were computed before slimming, on the full inputs.
    """
    for stock in result["stocks"]:
        stock["provenance"] = _summarize_ids(stock["provenance"])
        quarters = [
            f["period_end"]
            for f in stock.pop("fundamentals", [])
            if f.get("period_type") == "quarter"
        ]
        stock["latest_financial_period"] = max(quarters)[:10] if quarters else None


_PAYLOADS: dict[str, dict] = {}  # completed results are immutable: parse each once


def _legacy(result: dict | None) -> bool:
    """Results stored before stage 3 lack the cutoff, freshness inputs and contract fields."""
    return bool(result) and "known_at" not in result


def run_payload(run_id: str | None) -> dict:
    """Stored result of ``run_id`` (default: latest completed stage-3 analysis).

    Callers must not mutate it (it is cached); make_report works on a deep copy.
    """
    if run_id in _PAYLOADS:
        return _PAYLOADS[run_id]
    with Session(engine) as session:
        if run_id:
            job = session.get(Job, run_id)
            if job is None or job.kind != "analysis":
                raise ApiError(404, "RUN_NOT_FOUND", "Không tìm thấy lần chạy", {"run_id": run_id})
            if job.status != "completed" or not job.result:
                raise ApiError(
                    409,
                    "RUN_NOT_COMPLETED",
                    "Lần chạy chưa hoàn thành",
                    {"run_id": run_id, "status": job.status},
                )
            if _legacy(job.result):
                raise ApiError(
                    409,
                    "RUN_FORMAT_LEGACY",
                    "Lần chạy trước giai đoạn 3 (định dạng cũ, thiếu mốc cắt dữ liệu): "
                    "hãy chạy lại",
                    {"run_id": run_id},
                )
            if len(_PAYLOADS) >= 4:
                _PAYLOADS.pop(next(iter(_PAYLOADS)))
            _PAYLOADS[run_id] = job.result
            return job.result
        # Stage-3 analyses have a Run row; pre-stage-3 (legacy) jobs do not. No JSON parsing.
        latest = session.scalar(
            select(Job.id)
            .join(Run, Run.id == Job.id)
            .where(Job.kind == "analysis", Job.status == "completed", Run.kind == "analysis")
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        if latest is None:
            raise ApiError(
                404, "RUN_NOT_FOUND", "Chưa có kết quả phân tích: hãy chạy POST /api/runs"
            )
    return run_payload(latest)


def run_settings(run_id: str) -> Settings:
    """The configuration the run was scored with (recomputations must use it)."""
    with Session(engine) as session:
        record = session.get(AnalysisRun, run_id)
        if record is None:
            raise ApiError(404, "RUN_NOT_FOUND", "Không tìm thấy lần chạy", {"run_id": run_id})
        return Settings.model_validate(record.config_snapshot)


def _iso_date(value: Any) -> date | None:
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def freshness(payload: dict, stocks: list[dict] | None = None) -> dict:
    stocks = payload["stocks"] if stocks is None else stocks
    settings = load_settings()
    stale_days = settings.data_requirements.get("price_stale_calendar_days", 7)
    as_of = date.fromisoformat(payload["as_of_date"])
    sessions = {s["symbol"]: _iso_date((s.get("last_price") or {}).get("session")) for s in stocks}
    periods = [_iso_date(s.get("latest_financial_period")) for s in stocks]
    checks = [
        vn((s["breakdown"].get("NEWS") or {}).get("detail", {}).get("checked_at")) for s in stocks
    ]
    known = [d for d in sessions.values() if d]
    periods = [p for p in periods if p]
    checks = [c for c in checks if c]
    return {
        "known_at": vn(payload["known_at"]),
        "as_of_date": as_of,
        "price_note": price_note(
            as_of,
            max(known, default=None),
            vn(payload["known_at"]),
            settings.sources.get("price_complete_after_local"),
        ),
        "price_session_latest": max(known, default=None),
        "price_session_oldest": min(known, default=None),
        "financial_period_latest": max(periods, default=None),
        "financial_period_oldest": min(periods, default=None),
        "news_checked_latest": max(checks, default=None),
        "news_checked_oldest": min(checks, default=None),
        "stale_price_symbols": sorted(
            s for s, d in sessions.items() if d is None or (as_of - d).days > stale_days
        ),
    }


def price_note(
    as_of: date,
    latest: date | None,
    known_at: datetime | None = None,
    close_after: str | None = None,
) -> str:
    """Latest price session versus the analysis date, stated (never silently assumed).

    With ``known_at`` and the configured close time, a cutoff taken during the analysis
    day's own session says so: that session was still open, so its bars were not used.
    """
    day = f"{as_of:%d/%m/%Y}"
    if latest is None:
        return f"Ngày phân tích {day}: không có phiên giá nào trước mốc cắt"
    if latest >= as_of:
        return f"Giá mới nhất: phiên {latest:%d/%m/%Y}, đúng ngày phân tích"
    cut = vn(known_at) if known_at else None
    if as_of.weekday() >= 5:
        why = f"{day} là cuối tuần, không có phiên"
    elif (
        cut is not None
        and close_after
        and cut.date() == as_of
        and cut.time() < datetime.strptime(close_after, "%H:%M").time()
    ):
        why = (
            f"phiên {day} chưa đóng cửa tại mốc cắt {cut:%H:%M}; "
            "dữ liệu trong phiên không được dùng"
        )
    else:
        why = f"chưa có dữ liệu phiên {day} tại mốc cắt"
    return f"Ngày phân tích {day}; giá mới nhất: phiên {latest:%d/%m/%Y} ({why})"


RunQuery = Annotated[str | None, Query(pattern=UUID, description="Mặc định: lần chạy mới nhất")]


@app.get("/api/rankings", response_model=RankingResponse, responses=error_responses(404, 409))
def rankings(run_id: RunQuery = None) -> dict:
    payload = run_payload(run_id)
    stocks = {stock["symbol"]: stock for stock in payload["stocks"]}

    def traced_rows(rows):
        return [
            {
                **row,
                "source": stocks.get(row["symbol"], {}).get("provenance", {}).get("source"),
                "as_of_date": payload["as_of_date"],
                "price_as_of": (stocks.get(row["symbol"], {}).get("last_price") or {}).get(
                    "session"
                ),
                "financials_period": stocks.get(row["symbol"], {}).get("latest_financial_period"),
                "news_cutoff": vn(payload["known_at"]),
            }
            for row in rows
        ]

    by_sector: dict[str, list[str]] = defaultdict(list)
    for row in payload["main_ranking"]:
        by_sector[row["sector"]].append(row["symbol"])
    return {
        **{
            k: payload[k]
            for k in (
                "run_id",
                "as_of_date",
                "config_hash",
                "config_versions",
                "data_hash",
                "result_hash",
                "peer_universe",
                "main_ranking",
                "secondary_ranking",
                "timing",
                "disclaimer",
            )
        },
        "known_at": vn(payload["known_at"]),
        "generated_at": now_vn(),
        "membership": payload.get("membership"),
        "data_freshness": freshness(payload),
        "by_sector": dict(by_sector),
        "score_meaning": load_settings().scoring["score_meaning"],
        "main_ranking": traced_rows(payload["main_ranking"]),
        "secondary_ranking": traced_rows(payload["secondary_ranking"]),
    }


@app.get(
    "/api/runs/{run_id}/sensitivity",
    response_model=SensitivityResponse,
    responses=error_responses(404, 409),
)
def sensitivity(run_id: RunId) -> dict:
    payload = run_payload(run_id)
    data = payload.get("sensitivity") or {}
    return {
        "run_id": run_id,
        "as_of_date": payload["as_of_date"],
        "base": data.get("base"),
        "stocks": data.get("stocks"),
        "sets": data.get("sets", {}),
        "per_stock": data.get("per_stock", {}),
        "note": "Chỉ đổi trọng số FA/TA/NEWS trên cùng dữ liệu; không dùng cho bảng chính.",
    }


Symbol = Annotated[str, Path(pattern=SYMBOL, description="Mã cổ phiếu")]


def _summarize_ids(provenance: dict) -> dict:
    """Input record ids as count/range/sha256 (full lists: ?include_ids=true or the DB)."""
    summary = dict(provenance)
    for key in ("price_ids", "fundamental_ids", "news_ids"):
        ids = sorted(provenance.get(key) or [])
        summary[key] = {
            "count": len(ids),
            "min_id": ids[0] if ids else None,
            "max_id": ids[-1] if ids else None,
            "sha256": hashlib.sha256(json.dumps(ids).encode()).hexdigest(),
        }
    return summary


def _stock(payload: dict, symbol: str) -> dict:
    stock = next((s for s in payload["stocks"] if s["symbol"] == symbol.upper()), None)
    if stock is None:
        raise ApiError(
            404,
            "STOCK_NOT_IN_RUN",
            "Mã không được phân tích trong lần chạy này",
            {"symbol": symbol.upper(), "run_id": payload["run_id"]},
        )
    return stock


@app.get(
    "/api/stocks/{symbol}/analysis",
    response_model=StockAnalysisResponse,
    responses=error_responses(404, 409),
)
def stock_analysis(
    symbol: Symbol,
    run_id: RunQuery = None,
    include_ids: Annotated[
        bool, Query(description="Trả đủ danh sách id bản ghi đầu vào (có thể > 100 KB)")
    ] = False,
) -> dict:
    payload = run_payload(run_id)
    stock = _stock(payload, symbol)
    body = {k: v for k, v in stock.items() if k not in ("fundamentals", "news")}
    if include_ids:  # full lists live in analysis_runs.input_record_ids
        with Session(engine) as session:
            record = session.get(AnalysisRun, payload["run_id"])
            ids = (record.input_record_ids or {}).get(stock["symbol"], {}) if record else {}
        body["provenance"] = {**stock["provenance"], **ids}
    return {
        **body,
        "run_id": payload["run_id"],
        "as_of_date": payload["as_of_date"],
        "known_at": vn(payload["known_at"]),
        "data_freshness": freshness(payload, [stock]),
        "config_hash": payload["config_hash"],
        "data_hash": payload["data_hash"],
        "disclaimer": payload["disclaimer"],
    }


@app.get(
    "/api/stocks/{symbol}/financials",
    response_model=FinancialsResponse,
    responses=error_responses(404, 409),
)
def stock_financials(
    symbol: Symbol,
    run_id: RunQuery = None,
    statement: Annotated[str | None, Query(pattern="^(income|balance|cashflow|ratio)$")] = None,
    quarters: Annotated[int, Query(ge=1, le=20)] = 8,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict:
    """Stored statements known at the run's cutoff (newest vintage per period)."""
    from backend.app.data.store import get_fundamentals

    payload = run_payload(run_id)
    _stock(payload, symbol)
    settings = run_settings(payload["run_id"])
    known_at = datetime.fromisoformat(payload["known_at"])
    frame = get_fundamentals(
        symbol.upper(), known_at=known_at, source=settings.sources["provider_source"]
    )
    rows: list[dict] = []
    periods: list[date] = []
    if not frame.empty:
        frame = frame.loc[frame.period_type.eq("quarter")]
        periods = sorted({_iso_date(p) for p in frame.period_end}, reverse=True)[:quarters]
        frame = frame.loc[frame.period_end.map(_iso_date).isin(periods)]
        if statement:
            frame = frame.loc[frame.metric.str.startswith(statement + ":")]
        frame = frame.sort_values(["period_end", "metric", "fetched_at"])
        frame = frame.drop_duplicates(["metric", "period_end"], keep="last")
        frame = frame.sort_values(["metric", "period_end"], ascending=[True, False])
        for item in frame.to_dict("records"):
            kind, _, name = str(item["metric"]).partition(":")
            value = item.get("value")
            rows.append(
                {
                    "statement": kind,
                    "metric": name,
                    "period_end": _iso_date(item["period_end"]),
                    "period_type": item["period_type"],
                    "value": None if value is None or value != value else float(value),
                    "unit": item.get("unit"),
                    "source": item["source"],
                    "fetched_at": vn(item["fetched_at"]),
                    "available_at": vn(item["available_at"]),
                }
            )
    return {
        "symbol": symbol.upper(),
        "run_id": payload["run_id"],
        "known_at": vn(known_at),
        "periods": periods,
        "items": rows[offset : offset + limit],
        "page": page(len(rows), limit, offset),
    }


@app.get(
    "/api/stocks/{symbol}/news",
    response_model=NewsResponse,
    responses=error_responses(404, 409),
)
def stock_news(
    symbol: Symbol, run_id: RunQuery = None, limit: Limit = 20, offset: Offset = 0
) -> dict:
    """Every news item known at the run's cutoff, scored with the run's configuration."""
    from backend.app.analysis.news import score_news
    from backend.app.analysis.scoring import score_news_component
    from backend.app.data.store import get_news, latest_news_check

    payload = run_payload(run_id)
    stock = _stock(payload, symbol)
    settings = run_settings(payload["run_id"])
    known_at = datetime.fromisoformat(payload["known_at"])
    source = settings.sources["provider_source"]
    window = settings.data_requirements["news_window_days"]
    news = get_news([symbol.upper()], window, known_at=known_at, source=source)
    check = latest_news_check(symbol.upper(), known_at=known_at, source=source)
    component = score_news_component(news, check, settings.scoring, known_at)
    full = (
        score_news(news, settings.scoring, known_at, max_items=None)
        if news is not None and not news.empty
        else None
    )
    items = full.breakdown.get("items", []) if full else []
    counts = (full.breakdown.get("counts") if full else None) or {}
    if component.score != stock["news_score"]:
        raise ApiError(
            409,
            "RECOMPUTE_MISMATCH",
            "Điểm NEWS tính lại khác điểm đã lưu của lần chạy",
            {"stored": stock["news_score"], "recomputed": component.score},
        )
    return {
        "symbol": symbol.upper(),
        "run_id": payload["run_id"],
        "known_at": vn(known_at),
        "window_days": window,
        "status": component.status,
        "score": component.score,
        "flags": (component.breakdown or {}).get("flags", []),
        "reasons": component.reasons,
        "counts": counts,
        "items": items[offset : offset + limit],
        "page": page(len(items), limit, offset),
    }


@app.get(
    "/api/stocks/{symbol}/prices",
    response_model=PriceResponse,
    responses=error_responses(404, 409, 422),
)
def stock_prices(
    symbol: Symbol,
    start: date | None = None,
    end: date | None = None,
    as_of: date | None = None,
    run_id: RunQuery = None,
    indicators: bool = False,
) -> dict:
    """Stored bars only (no network). ``run_id`` or ``as_of`` limits to what was known then.

    ``indicators=true`` adds MA/RSI/MACD series computed by the scoring code (ta.py, same
    parameters as config), warmed up on earlier stored bars so the window has no gap.
    """
    from backend.app.analysis.service import cutoff_for, price_series

    settings = load_settings()
    known_at = None
    if run_id:
        payload = run_payload(run_id)
        known_at = datetime.fromisoformat(payload["known_at"])
        last = date.fromisoformat(payload["as_of_date"])
        # The chart stops at the session the run scored (an incomplete same-day session,
        # stored before the close, is known at the cutoff but was not used).
        stock = next((s for s in payload["stocks"] if s["symbol"] == symbol.upper()), None)
        session = ((stock or {}).get("last_price") or {}).get("session")
        if session:
            last = min(last, date.fromisoformat(str(session)[:10]))
        end = min(end or last, last)
    elif as_of is not None:
        known_at, last = cutoff_for(as_of, settings)
        end = min(end or last, last)
    end = end or today()
    start = start or end - timedelta(days=400)
    if start > end or (end - start).days > 6 * 366:
        raise ApiError(
            422,
            "INVALID_DATE_RANGE",
            "Khoảng ngày không hợp lệ (tối đa 6 năm)",
            {"start": start, "end": end},
        )
    series = price_series(symbol.upper(), start, end, settings, known_at)
    body = {**series, "known_at": vn(known_at)}
    if indicators:
        warm = price_series(symbol.upper(), start - timedelta(days=420), end, settings, known_at)
        body["indicators"] = indicator_series(warm["bars"], start, settings)
    return body


def indicator_series(bars: list[dict], start: date, settings: Settings) -> dict:
    """Chart series from ta.py; points before ``start`` (warm-up) and undefined values
    (not enough sessions yet) are dropped, never filled."""
    import pandas as pd

    from backend.app.analysis.ta import compute_ma, compute_macd, compute_rsi

    ta = settings.scoring["ta"]
    if not bars:
        return {"params": ta_params(ta), "series": {}}
    frame = pd.DataFrame(bars)
    close = frame["close"].astype(float)
    macd, signal, hist = compute_macd(close, **ta["macd"])
    raw = {
        **{f"ma{w}": compute_ma(close, w) for w in ta["ma_windows"]},
        f"rsi{ta['rsi_window']}": compute_rsi(close, ta["rsi_window"]),
        "macd": macd,
        "macd_signal": signal,
        "macd_histogram": hist,
    }
    days = frame["time"].astype(str).str[:10]
    keep = days >= start.isoformat()
    series = {
        name: [
            {"time": day, "value": round(float(value), 6)}
            for day, value, ok in zip(days, values, keep, strict=True)
            if ok and pd.notna(value)
        ]
        for name, values in raw.items()
    }
    return {"params": ta_params(ta), "series": series}


def ta_params(ta: dict) -> dict:
    return {"ma_windows": ta["ma_windows"], "rsi_window": ta["rsi_window"], "macd": ta["macd"]}


def _documents_cfg() -> dict:
    from backend.app.documents import load_documents_config

    return load_documents_config()


def _documents_online() -> None:
    """Demo mode is offline and SYNTHETIC: no download from Zenodo (upload still works)."""
    if data_mode.current() == data_mode.DEMO:
        raise ApiError(409, "DEMO_MODE_OFFLINE", "Chế độ demo chạy offline: không tải từ Zenodo")


def _document_error(exc) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message, exc.details)


def document_out(document, cfg: dict) -> dict:
    return {
        "id": document.id,
        "symbol": document.symbol,
        "doc_type": document.doc_type,
        "doc_type_label": cfg["types"].get(document.doc_type, document.doc_type),
        "fiscal_year": document.fiscal_year,
        "period": document.period,
        "title": document.title,
        "file_name": document.file_name,
        "pages": document.pages,
        "size_bytes": document.size_bytes,
        "sha256": document.sha256,
        "source": document.source,
        "source_url": document.source_url,
        "license": document.license,
        "published_at": document.published_at,
        "available_at": document.available_at,
        "publication_inferred": document.publication_inferred,
        "text_status": document.text_status,
        "text_pages": document.text_pages,
        "ocr_pages": document.ocr_pages,
        "flags": document.flags or [],
        "created_at": vn(document.created_at),
        "download_url": f"/api/documents/{document.id}/file",
    }


DocType = Annotated[
    str | None,
    Query(
        pattern="^(annual_report|financial_statement_year|financial_statement_quarter|"
        "business_results|company_news|other)$"
    ),
]
Year = Annotated[int | None, Query(ge=1990, le=2100)]


@app.get("/api/documents", response_model=DocumentListResponse, responses=error_responses(422))
def documents(
    symbol: Annotated[str | None, Query(pattern=SYMBOL)] = None,
    type: DocType = None,  # noqa: A002 - spec query name
    year: Year = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict:
    """Stored documents (filters) and, with ``q``, full-text hits with page numbers."""
    from backend.app.db.models import Document
    from backend.app.documents import DocumentError
    from backend.app.documents.search import search

    cfg = _documents_cfg()
    with Session(engine) as session:
        stmt = select(Document)
        if symbol:
            stmt = stmt.where(Document.symbol == symbol.upper())
        if type:
            stmt = stmt.where(Document.doc_type == type)
        if year:
            stmt = stmt.where(Document.fiscal_year == year)
        rows = session.scalars(
            stmt.order_by(Document.symbol, Document.fiscal_year.desc(), Document.id)
        ).all()
        listed = [document_out(d, cfg) for d in rows]
    body = {
        "filters": {"symbol": symbol, "type": type, "year": year, "q": q},
        "documents": listed if q else listed[offset : offset + limit],
        "hits": None,
        "hits_total": None,
        "not_found_message": None,
        "page": page(len(listed), limit, offset),
    }
    if q:
        try:
            hits, total = search(
                engine, q, symbol, type, year, limit, offset, cfg["search"]["snippet_tokens"]
            )
        except DocumentError as exc:
            raise _document_error(exc) from None
        body |= {"hits": hits, "hits_total": total, "page": page(total, limit, offset)}
        if not total:
            body["not_found_message"] = "Không tìm thấy trong các tài liệu đã lưu"
    return body


@app.get("/api/documents/coverage", response_model=DocumentCoverageResponse)
def document_coverage() -> dict:
    """Per configured VN30 symbol: index entries (Zenodo) and stored documents."""
    from backend.app.db.models import Document, DocumentCatalogEntry
    from backend.app.documents.catalog import source_id
    from backend.app.documents.ingest import ocr_available

    cfg = _documents_cfg()
    symbols = sorted(sector_map())
    with Session(engine) as session:
        catalog = session.scalars(
            select(DocumentCatalogEntry).where(DocumentCatalogEntry.source == source_id(cfg))
        ).all()
        stored = session.scalars(select(Document)).all()
        by_sha = {d.sha256: d.id for d in stored}
        rows = []
        for symbol in symbols:
            entries = sorted(
                (e for e in catalog if e.symbol == symbol),
                key=lambda e: e.fiscal_year or 0,
                reverse=True,
            )
            mine = [d for d in stored if d.symbol == symbol]
            rows.append(
                {
                    "symbol": symbol,
                    "status": "CO_TAI_LIEU" if entries or mine else "CHUA_CO",
                    "catalog": [
                        {
                            "catalog_id": e.id,
                            "fiscal_year": e.fiscal_year,
                            "size_bytes": e.size_bytes,
                            "stored_document_id": by_sha.get(e.sha256),
                            "note": e.note,
                        }
                        for e in entries
                    ],
                    "stored": len(mine),
                    "stored_types": sorted({d.doc_type for d in mine}),
                }
            )
        latest = max(catalog, key=lambda e: e.imported_at, default=None)
    usable, reason = ocr_available(cfg)
    return {
        "source": source_id(cfg),
        "doi": cfg["zenodo"]["doi"],
        "license": "CC-BY-4.0",
        "attribution": cfg["zenodo"]["attribution"],
        "index_imported_at": vn(latest.imported_at) if latest else None,
        "index_sha256": latest.index_sha256 if latest else None,
        "document_type_in_index": cfg["types"][cfg["zenodo"]["document_type"]],
        "symbols_total": len(symbols),
        "symbols_with_documents": sum(r["status"] == "CO_TAI_LIEU" for r in rows),
        "rows": rows,
        "ocr": {"available": usable, "reason": reason, "language": cfg["ocr"]["language"]},
        "types": cfg["types"],
        "limitations": [
            "Chỉ mục Zenodo chỉ có báo cáo thường niên; BCTC quý/năm, kết quả kinh doanh và "
            "tin doanh nghiệp chỉ có khi người dùng tải lên.",
            "Chỉ mục không có ngày công bố: ngày có hiệu lực được suy luận (cờ "
            "PUBLICATION_INFERRED). Tài liệu không dùng để chấm điểm.",
            "Tìm kiếm bỏ dấu thanh nhưng giữ chữ đ: gõ 'đ' khi tìm từ có đ.",
            "Tóm tắt là các câu trích nguyên văn kèm số trang, không diễn giải.",
        ],
    }


@app.post(
    "/api/documents/catalog/refresh",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(409),
)
def refresh_document_catalog(background_tasks: BackgroundTasks) -> dict:
    """Import the Zenodo index (licence checked first) for the configured VN30 symbols."""
    from backend.app.documents.catalog import import_index

    _documents_online()
    cfg = _documents_cfg()
    symbols = sorted(sector_map())

    def operation(control: JobControl) -> dict:
        control.checkpoint(0, 1, "Đọc chỉ mục Zenodo")
        return import_index(engine, cfg, symbols)

    return accepted(schedule("documents", background_tasks, operation), "documents")


@app.post(
    "/api/documents/fetch",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(404, 409, 422),
)
def fetch_documents(request: FetchDocumentsRequest, background_tasks: BackgroundTasks) -> dict:
    """Download index entries from Zenodo (range requests, SHA-256 checked) and index them."""
    from backend.app.db.models import DocumentCatalogEntry
    from backend.app.documents.catalog import fetch_documents as fetch

    _documents_online()
    cfg = _documents_cfg()
    ids = sorted(set(request.catalog_ids))
    with Session(engine) as session:
        known = set(
            session.scalars(select(DocumentCatalogEntry.id).where(DocumentCatalogEntry.id.in_(ids)))
        )
    if missing := sorted(set(ids) - known):
        raise ApiError(404, "CATALOG_ENTRY_NOT_FOUND", "Không có trong chỉ mục", missing)
    return accepted(
        schedule("documents", background_tasks, lambda control: fetch(engine, cfg, ids, control)),
        "documents",
    )


@app.post(
    "/api/documents/upload",
    status_code=201,
    response_model=DocumentOut,
    responses=error_responses(413, 422),
)
async def upload_document(
    file: UploadFile,
    symbol: Annotated[str, Form(pattern=SYMBOL)],
    doc_type: Annotated[str, Form()],
    fiscal_year: Annotated[int | None, Form(ge=1990, le=2100)] = None,
    period: Annotated[str | None, Form(pattern=r"^\d{4}(-Q[1-4]|-H[12])?$")] = None,
    published_at: Annotated[date | None, Form()] = None,
    source_url: Annotated[str | None, Form(max_length=500)] = None,
) -> dict:
    """Manual upload of a PDF the user is entitled to use; stored once per SHA-256."""
    from backend.app.documents import DocumentError
    from backend.app.documents.ingest import store_pdf

    cfg = _documents_cfg()
    symbol = symbol.upper()
    if symbol not in sector_map():
        raise ApiError(422, "SYMBOL_NOT_IN_UNIVERSE", "Mã không thuộc danh sách VN30 cấu hình")
    if doc_type not in cfg["types"]:
        raise ApiError(422, "UNKNOWN_DOCUMENT_TYPE", "Loại tài liệu không hợp lệ", cfg["types"])
    if source_url and not re.match(r"^https?://", source_url):
        raise ApiError(422, "INVALID_SOURCE_URL", "Link nguồn phải bắt đầu bằng http(s)://")
    if published_at and published_at > today():
        raise ApiError(422, "FUTURE_PUBLICATION", "Ngày công bố ở tương lai")
    limit = cfg["max_upload_mb"] * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "FILE_TOO_LARGE", f"Tệp vượt {cfg['max_upload_mb']} MB")
    name = PathLib(file.filename or "tai-lieu.pdf").name
    year_label = fiscal_year or (int(period[:4]) if period else None)
    label = period or fiscal_year or ""
    try:
        document = store_pdf(
            engine,
            data,
            {
                "symbol": symbol,
                "doc_type": doc_type,
                "fiscal_year": year_label,
                "period": period,
                "title": f"{cfg['types'][doc_type]} {label} – {symbol}".replace("  ", " "),
                "file_name": name,
                "source": "upload",
                "source_url": source_url,
                "license": "Người dùng tải lên (người dùng chịu trách nhiệm quyền sử dụng)",
                "published_at": published_at,
                "flags": ["USER_UPLOAD"],
            },
            cfg,
        )
    except DocumentError as exc:
        raise _document_error(exc) from None
    return document_out(document, cfg)


DocumentId = Annotated[int, Path(ge=1)]


def _document(document_id: int):
    from backend.app.db.models import Document

    with Session(engine) as session:
        document = session.get(Document, document_id)
        if document is None:
            raise ApiError(404, "DOCUMENT_NOT_FOUND", "Không tìm thấy tài liệu", document_id)
        session.expunge(document)
        return document


def citation(document, page_no: int | None = None) -> str:
    where = f", trang {page_no}" if page_no else ""
    return f"{document.title} ({document.file_name}{where}); nguồn: {document.source}"


@app.get("/api/documents/{document_id}", response_model=DocumentOut, responses=error_responses(404))
def document_detail(document_id: DocumentId) -> dict:
    return document_out(_document(document_id), _documents_cfg())


@app.get("/api/documents/{document_id}/file", responses=error_responses(404))
def document_file(document_id: DocumentId) -> FileResponse:
    document = _document(document_id)
    path = PROJECT_ROOT / document.relative_path
    if not path.is_file():
        raise ApiError(404, "DOCUMENT_FILE_MISSING", "Tệp PDF không còn trên máy")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=document.file_name,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@app.get(
    "/api/documents/{document_id}/pages/{page_no}",
    response_model=DocumentPageResponse,
    responses=error_responses(404),
)
def document_page(document_id: DocumentId, page_no: Annotated[int, Path(ge=1)]) -> dict:
    from backend.app.db.models import DocumentPage

    document = _document(document_id)
    with Session(engine) as session:
        row = session.scalar(
            select(DocumentPage).where(
                DocumentPage.document_id == document_id, DocumentPage.page_no == page_no
            )
        )
        if row is None:
            raise ApiError(404, "PAGE_NOT_FOUND", "Không có trang này", {"pages": document.pages})
        method, body = row.method, row.text
    return {
        "document_id": document_id,
        "page": page_no,
        "pages": document.pages,
        "method": method,
        "text": body,
        "citation": citation(document, page_no),
    }


@app.get(
    "/api/documents/{document_id}/summary",
    response_model=DocumentSummaryResponse,
    responses=error_responses(404, 422),
)
def document_summary(
    document_id: DocumentId,
    topic: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> dict:
    """Verbatim sentences with page numbers; nothing found -> found=false, "Không tìm thấy"."""
    from backend.app.documents import DocumentError
    from backend.app.documents.search import summarize

    cfg = _documents_cfg()
    document = _document(document_id)
    topics = cfg["summary"]["topics"]
    if topic and topic not in topics:
        raise ApiError(422, "UNKNOWN_TOPIC", "Chủ đề không hợp lệ", sorted(topics))
    terms = list(topics[topic]["terms"]) if topic else re.split(r"[,;]", q or "")
    terms = [t.strip() for t in terms if t.strip()]
    try:
        sentences = summarize(engine, document_id, terms, cfg)
    except DocumentError as exc:
        raise _document_error(exc) from None
    if document.text_status == "NO_TEXT_LAYER":
        message = "Không tìm thấy: tài liệu chưa trích xuất được chữ (cần OCR)"
    elif not sentences:
        message = "Không tìm thấy nội dung khớp trong tài liệu"
    else:
        message = f"{len(sentences)} câu trích nguyên văn, kèm số trang"
    return {
        "document_id": document_id,
        "topic": topic,
        "terms": terms,
        "found": bool(sentences),
        "message": message,
        "method": "Trích câu nguyên văn chứa từ khóa chủ đề (không sinh văn bản, không diễn giải)",
        "sentences": sentences,
        "citation": citation(document),
    }


# --- backtests --------------------------------------------------------------------------------


@app.post(
    "/api/backtests",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(409, 422),
)
def create_backtest(request: BacktestRequest, background_tasks: BackgroundTasks) -> dict:
    from backend.app.backtest.engine import run_backtest

    settings = load_settings()
    params = request.model_dump(mode="json", exclude_none=True)
    params.setdefault("mode", settings.backtest["default_mode"])
    params.setdefault("top_n", settings.backtest["top_n"])
    params.setdefault("rebalance", settings.backtest["rebalance"])
    for key in ("buy_fee", "sell_fee", "sell_tax", "slippage"):
        params.setdefault(key, settings.backtest[key])
    params["symbols"] = [s.upper() for s in params.get("symbols") or sorted(sector_map())]
    problems = []
    if params["top_n"] > len(params["symbols"]):
        problems.append("Số mã nắm giữ vượt số mã đã chọn")
    if params["sell_fee"] + params["sell_tax"] >= 1:
        problems.append("Tổng phí và thuế bán phải nhỏ hơn 100%")
    if params["mode"] not in settings.backtest["modes"]:
        problems.append("Chế độ điểm không hợp lệ")
    if params["rebalance"] not in {"monthly", "quarterly"}:
        problems.append("Tần suất tái cân bằng không hợp lệ")
    if params["dataset"] == "synthetic" and (
        params["mode"] != "S_ex_news" or params["rebalance"] != "monthly"
    ):
        problems.append("SYNTHETIC chỉ kiểm tra cơ chế FA/TA theo tháng, không backtest NEWS")
    if params["dataset"] == "real" and request.relation is not None:
        problems.append("Quan hệ biết trước/ngẫu nhiên chỉ dành cho SYNTHETIC")
    if (request.end_date and request.end_date > today()) or (
        request.start_date and request.start_date >= (request.end_date or today())
    ):
        problems.append("Khoảng backtest phải kết thúc trước hoặc tại ngày hiện tại")
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems), params)
    return accepted(
        schedule(
            "backtest", background_tasks, lambda control: run_backtest(params, settings, control)
        ),
        "backtest",
    )


@app.get("/api/backtests/{backtest_id}", response_model=JobResult, responses=error_responses(404))
def backtest_result(backtest_id: JobId) -> dict:
    job = get_job(backtest_id)
    if job["kind"] != "backtest":
        raise ApiError(404, "JOB_NOT_FOUND", "Không tìm thấy tác vụ backtest")
    return job


# --- reports (async PDF) ----------------------------------------------------------------------


@app.post(
    "/api/backtests/{backtest_id}/report",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(404, 409),
)
def backtest_report(backtest_id: JobId, background_tasks: BackgroundTasks) -> dict:
    from backend.app.db.models import BacktestRun
    from backend.app.reports.pdf import create_report

    with Session(engine) as session:
        record = session.get(BacktestRun, backtest_id)
        if record is None:
            raise ApiError(404, "BACKTEST_NOT_FOUND", "Không tìm thấy lần backtest đã lưu")
        result = copy.deepcopy(record.results)

    def render(control):
        control.checkpoint(0, 1, "backtest_pdf")
        cfg = result["config_snapshot"]["effective_backtest"]
        path = create_report(
            {
                "as_of_date": result["end_date"],
                "config_hash": result["config_hash"],
                "data_hash": result["data_hash"],
                "backtest_result": result,
                "stocks": [],
                "config_versions": {"backtest": cfg["version"]},
            },
            "backtest",
        )
        with Session(engine) as session:
            record = session.get(BacktestRun, backtest_id)
            record.results = {
                **record.results,
                "pdf": {
                    "relative_path": path.name,
                    "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                },
            }
            session.commit()
        control.checkpoint(1, 1, "backtest_pdf_complete")
        return {"download_url": f"/api/backtests/{backtest_id}/report", "kind": "backtest"}

    return accepted(schedule("report", background_tasks, render), "report")


@app.get(
    "/api/backtests/{backtest_id}/report",
    response_class=FileResponse,
    responses=error_responses(404),
)
def download_backtest_report(backtest_id: JobId):
    from backend.app.db.models import BacktestRun

    with Session(engine) as session:
        record = session.get(BacktestRun, backtest_id)
        artifact = (record.results if record else {}).get("pdf", {})
    root = (PROJECT_ROOT / "reports_out").resolve()
    path = (root / artifact.get("relative_path", "")).resolve()
    if path.parent != root or path.suffix != ".pdf" or not path.is_file():
        raise ApiError(404, "REPORT_NOT_FOUND", "Chưa có PDF backtest")
    if hashlib.sha256(path.read_bytes()).hexdigest() != artifact.get("file_sha256"):
        raise ApiError(404, "REPORT_NOT_FOUND", "PDF backtest không khớp hash đã lưu")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


def make_report(kind: str, payload: dict, symbol: str | None = None) -> dict:
    from backend.app.analysis.service import _clean, _recent_periods, price_series
    from backend.app.data.store import get_fundamentals
    from backend.app.reports.pdf import create_report

    payload = copy.deepcopy(payload)  # the cached run payload is shared and immutable
    settings = run_settings(payload["run_id"])
    # The same freshness block as the dashboard (latest session vs analysis date, etc.).
    payload["data_freshness"] = json.loads(json.dumps(freshness(payload), default=str))
    as_of = date.fromisoformat(payload["as_of_date"])
    known_at = datetime.fromisoformat(payload["known_at"])
    source = settings.sources["provider_source"]
    quarters = settings.data_requirements["valuation_history_quarters"]
    started = perf_counter()
    for stock in payload["stocks"]:  # chart and statement data as known at the run's cutoff
        # The summary shows rankings, not per-stock charts: load series for the stock PDF only.
        if symbol is not None and stock["symbol"] == symbol:
            # Like the dashboard chart: stop at the session the run scored, so a same-day
            # session stored before the close (known at the cutoff, not scored) is not drawn.
            session = (stock.get("last_price") or {}).get("session")
            last = min(as_of, date.fromisoformat(str(session)[:10])) if session else as_of
            series = price_series(
                stock["symbol"], last - timedelta(days=400), last, settings, known_at
            )
            stock["prices"] = [
                {**bar, "price_unit": series["price_unit"], "source": series["source"]}
                for bar in series["bars"]
            ]
            facts = get_fundamentals(stock["symbol"], known_at=known_at, source=source)
            stock["fundamentals"] = _clean(_recent_periods(facts, quarters).to_dict("records"))
    try:
        path = create_report(payload, kind, symbol)
    except (ImportError, RuntimeError) as exc:
        raise ApiError(503, "PDF_UNAVAILABLE", "Chưa đủ thư viện hoặc font để tạo PDF") from exc
    seconds = round(perf_counter() - started, 4)
    report_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add(
            ReportArtifact(
                id=report_id,
                analysis_run_id=payload["run_id"],
                kind=kind,
                symbol=symbol,
                created_at=now,
                relative_path=path.name,
                file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
        session.add(
            Run(
                id=report_id,
                kind="report",
                as_of_date=as_of,
                symbols=[symbol] if symbol else [s["symbol"] for s in payload["stocks"]],
                status="completed",
                progress=1,
                config_hash=payload["config_hash"],
                started_at=now - timedelta(seconds=seconds),
                finished_at=now,
            )
        )
        session.add(
            RunLog(
                run_id=report_id,
                symbol=symbol,
                stage=f"pdf_{kind}",
                status="OK",
                seconds=seconds,
                message=path.name,
                logged_at=now,
            )
        )
        session.commit()
    return {
        "report_id": report_id,
        "run_id": payload["run_id"],
        "kind": kind,
        "seconds": seconds,
        "download_url": f"/api/reports/{report_id}/download",
    }


def _schedule_report(tasks, kind: str, run_id: str | None, symbol: str | None = None) -> dict:
    payload = run_payload(run_id)  # 404/409 now, not inside the job
    if symbol:
        _stock(payload, symbol)
    job_id = schedule("report", tasks, lambda control: make_report(kind, payload, symbol))
    return accepted(job_id, "report")


@app.post(
    "/api/reports/summary",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(404, 409),
)
def summary_report(background_tasks: BackgroundTasks, request: ReportRequest | None = None) -> dict:
    return _schedule_report(background_tasks, "summary", (request or ReportRequest()).run_id)


@app.post(
    "/api/reports/stock/{symbol}",
    status_code=202,
    response_model=JobAccepted,
    responses=error_responses(404, 409),
)
def stock_report(
    symbol: Symbol, background_tasks: BackgroundTasks, request: ReportRequest | None = None
) -> dict:
    return _schedule_report(
        background_tasks, "stock", (request or ReportRequest()).run_id, symbol.upper()
    )


@app.get("/api/reports", response_model=ReportsPage)
def reports(limit: Limit = 20, offset: Offset = 0) -> dict:
    with Session(engine) as session:
        total = session.scalar(select(func.count()).select_from(ReportArtifact))
        rows = session.scalars(
            select(ReportArtifact)
            .order_by(ReportArtifact.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = [
            {
                "report_id": r.id,
                "kind": r.kind,
                "symbol": r.symbol,
                "run_id": r.analysis_run_id,
                "created_at": vn(r.created_at),
                "file_sha256": r.file_sha256,
                "download_url": f"/api/reports/{r.id}/download",
            }
            for r in rows
        ]
        return {"items": items, "page": page(total, limit, offset)}


@app.get(
    "/api/reports/{report_id}/download",
    response_class=FileResponse,
    responses=error_responses(404),
)
def download(report_id: Annotated[str, Path(pattern=UUID)]) -> FileResponse:
    """Only files registered in report_artifacts, resolved inside reports_out (no traversal)."""
    with Session(engine) as session:
        record = session.get(ReportArtifact, report_id)
        if record is None:
            raise ApiError(404, "REPORT_NOT_FOUND", "Không có báo cáo", {"report_id": report_id})
        root = (PROJECT_ROOT / "reports_out").resolve()
        path = (root / record.relative_path).resolve()
        if path.parent != root or path.suffix != ".pdf" or not path.is_file():
            raise ApiError(404, "REPORT_NOT_FOUND", "File báo cáo không hợp lệ")
        return FileResponse(path, media_type="application/pdf", filename=path.name)


# --- logs & data quality ----------------------------------------------------------------------


@app.get("/api/logs", response_model=LogsResponse)
def logs(
    run_id: Annotated[str | None, Query(max_length=36)] = None,
    kind: Annotated[str | None, Query(pattern="^(refresh|analysis|report)$")] = None,
    limit: Limit = 10,
    offset: Offset = 0,
    entries: Annotated[int, Query(ge=0, le=2000)] = 200,
) -> dict:
    """Stage timings: ingestion per symbol, analysis stages, PDF export."""
    with Session(engine) as session:
        stmt = select(Run)
        if run_id:
            stmt = stmt.where(Run.id == run_id)
        if kind:
            stmt = stmt.where(Run.kind == kind)
        total = session.scalar(select(func.count()).select_from(stmt.subquery()))
        runs = session.scalars(
            stmt.order_by(Run.started_at.desc()).limit(limit).offset(offset)
        ).all()
        output = []
        for run in runs:
            rows = session.scalars(
                select(RunLog).where(RunLog.run_id == run.id).order_by(RunLog.id)
            ).all()
            by_stage: dict[str, float] = defaultdict(float)
            for row in rows:
                by_stage[row.stage] += float(row.seconds)
            output.append(
                {
                    "run_id": run.id,
                    "kind": run.kind,
                    "status": run.status,
                    "as_of_date": run.as_of_date,
                    "symbols": len(run.symbols or []),
                    "progress": float(run.progress),
                    "started_at": vn(run.started_at),
                    "finished_at": vn(run.finished_at),
                    "seconds_by_stage": {k: round(v, 4) for k, v in by_stage.items()},
                    "entries": [
                        {
                            "symbol": row.symbol,
                            "stage": row.stage,
                            "status": row.status,
                            "seconds": float(row.seconds),
                            "message": row.message,
                            "logged_at": vn(row.logged_at),
                        }
                        for row in rows[:entries]
                    ],
                }
            )
        return {"items": output, "page": page(total, limit, offset)}


@app.get("/api/data/quality", response_model=QualityResponse)
def quality(
    symbol: Annotated[str | None, Query(pattern=SYMBOL)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict:
    with Session(engine) as session:
        stmt = select(DataQualityIssue)
        if symbol:
            stmt = stmt.where(DataQualityIssue.symbol == symbol.upper())
        total = session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = session.scalars(
            stmt.order_by(DataQualityIssue.id.desc()).limit(limit).offset(offset)
        )
        items = [
            {
                "symbol": i.symbol,
                "code": i.code,
                "detail": i.detail,
                "severity": i.severity,
                "as_of_date": i.as_of_date,
                "detected_at": vn(i.detected_at),
            }
            for i in rows
        ]
        return {"items": items, "page": page(total, limit, offset)}


# --- built dashboard: one local process serves API and UI -------------------------------------

# Scripts only from this server, no inline script, no plugins or framing: external text
# (news titles...) is rendered as text by React, and this blocks injected markup anyway.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


@app.get("/{path:path}", include_in_schema=False)
def dashboard(path: str):
    """frontend/dist (``npm run build``) with client-side routes falling back to index.html."""
    if path == "api" or path.startswith("api/"):
        raise StarletteHTTPException(404)
    dist = (PROJECT_ROOT / "frontend" / "dist").resolve()
    index = dist / "index.html"
    if not index.is_file():
        raise ApiError(
            404,
            "UI_NOT_BUILT",
            "Chưa build giao diện: chạy CHAY_UNG_DUNG.cmd hoặc npm run build trong frontend/",
        )
    target = (dist / path).resolve()
    if path and target.is_file() and target.is_relative_to(dist):
        immutable = target.is_relative_to(dist / "assets")  # content-hashed file names
        return FileResponse(
            target,
            headers={
                "Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache",
                "X-Content-Type-Options": "nosniff",
            },
        )
    return FileResponse(
        index,
        media_type="text/html",
        headers={
            "Content-Security-Policy": CSP,
            "Cache-Control": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )
