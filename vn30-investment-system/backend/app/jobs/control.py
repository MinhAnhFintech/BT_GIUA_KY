"""Cooperative job control: progress, stage and cancellation checkpoints.

A long operation receives a JobControl and calls ``checkpoint(done, total, stage)``
between units of work (one symbol). If a cancel was requested (POST /api/jobs/{id}/cancel)
the checkpoint raises JobCancelled, so work stops at a clean boundary: what was already
written stays consistent, nothing half-written.
"""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from backend.app.db.models import Job, Run


class JobCancelled(Exception):
    """Raised at a checkpoint after a cancel request."""

    code = "CANCELLED"


class JobControl:
    def __init__(self, engine: Engine, job_id: str, run_id: str | None = None):
        self.engine, self.job_id, self.run_id = engine, job_id, run_id

    def checkpoint(
        self, done: int | None = None, total: int | None = None, stage: str = ""
    ) -> None:
        with Session(self.engine) as session:
            job = session.get(Job, self.job_id)
            if job is None:
                return
            if done is not None and total:
                job.timing = {
                    **(job.timing or {}),
                    "stage": stage,
                    "progress": round(done / total, 4),
                }
                run = session.get(Run, self.run_id) if self.run_id else None
                if run is not None:
                    run.progress = round(done / total, 4)
            session.commit()
            if job.cancel_requested:
                raise JobCancelled(f"Đã dừng theo yêu cầu tại {stage or 'điểm kiểm tra'}")


class NullControl:
    """For CLI callers: no progress persistence, never cancelled."""

    def checkpoint(self, done=None, total=None, stage="") -> None:
        return None
