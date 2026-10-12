"""Resumable ingestion run: per-symbol progress and per-stage timings in run_logs.

A run killed mid-way (closed window, crash, restart) is marked ``interrupted``. Resuming
creates a new run linked by ``resumed_from`` that skips every symbol already finished in
the chain; price/financial caches make re-fetching a half-done symbol cheap.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.core.config import load_settings
from backend.app.db.locks import writer_lease
from backend.app.db.models import Run, RunLog
from backend.app.jobs.control import JobCancelled

SYMBOL_DONE = "symbol_done"


def _log(engine, run_id, symbol, stage, status, seconds, message=None) -> None:
    with Session(engine) as session:
        session.add(
            RunLog(
                run_id=run_id,
                symbol=symbol,
                stage=stage,
                status=status,
                seconds=round(float(seconds), 4),
                message=message,
                logged_at=datetime.now(UTC),
            )
        )
        session.commit()


def mark_stale_runs_interrupted(engine) -> int:
    """At process start nothing can still be running: flag leftovers as interrupted."""
    with Session(engine) as session:
        count = session.execute(
            update(Run)
            .where(Run.status == "running")
            .values(status="interrupted", finished_at=datetime.now(UTC))
        ).rowcount
        session.commit()
        return count


def completed_symbols(engine, run_id: str) -> set[str]:
    """Symbols finished in this run or any run it resumed from."""
    done: set[str] = set()
    with Session(engine) as session:
        current: str | None = run_id
        while current:
            done |= set(
                session.scalars(
                    select(RunLog.symbol).where(
                        RunLog.run_id == current, RunLog.stage == SYMBOL_DONE
                    )
                ).all()
            )
            run = session.get(Run, current)
            current = run.resumed_from if run else None
    return done


def resumable_run(engine, kind: str = "refresh") -> Run | None:
    """The newest run, if it did not complete. A later completed run (a finished resume
    or a fresh ``--all``) supersedes older interrupted runs, so they are not resumed."""
    with Session(engine) as session:
        run = session.scalar(
            select(Run).where(Run.kind == kind).order_by(Run.started_at.desc()).limit(1)
        )
        if run is None or run.status not in ("interrupted", "failed", "cancelled"):
            return None
        session.expunge(run)
        return run


def run_refresh(
    engine,
    updater,
    symbols: list[str],
    as_of: date,
    resume_from: str | None = None,
    on_symbol: Callable[[str, dict, int, int], None] | None = None,
) -> dict:
    """Refresh ``symbols`` (minus those finished in ``resume_from``'s chain)."""
    settings = load_settings()
    skip = completed_symbols(engine, resume_from) if resume_from else set()
    todo = [s for s in symbols if s not in skip]
    run_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(
            Run(
                id=run_id,
                kind="refresh",
                as_of_date=as_of,
                symbols=symbols,
                status="running",
                progress=len(skip) / max(len(symbols), 1),
                config_hash=settings.config_hash,
                started_at=datetime.now(UTC),
                resumed_from=resume_from,
            )
        )
        session.commit()
    results, status = [], "failed"
    try:
        with writer_lease(engine) as lease:
            for index, symbol in enumerate(todo, start=1):
                lease.heartbeat()
                result = updater.refresh_symbol(symbol, as_of)
                for stage, outcome in result["stages"].items():
                    detail = result["details"].get(stage)
                    _log(
                        engine,
                        run_id,
                        symbol,
                        stage,
                        detail.get("status", outcome) if isinstance(detail, dict) else outcome,
                        result["timing"].get(stage, 0),
                    )
                failed = sorted(k for k, v in result["stages"].items() if v != "OK")
                _log(
                    engine,
                    run_id,
                    symbol,
                    SYMBOL_DONE,
                    "OK" if not failed else "PARTIAL",
                    sum(result["timing"].values()),
                    ", ".join(failed) or None,
                )
                with Session(engine) as session:
                    session.get(Run, run_id).progress = (len(skip) + index) / len(symbols)
                    session.commit()
                results.append(result)
                if on_symbol:
                    on_symbol(symbol, result, len(skip) + index, len(symbols))
        status = "completed"
    except KeyboardInterrupt:
        status = "interrupted"
        raise
    except JobCancelled:
        # Raised by on_symbol between symbols: finished symbols stay done (resumable).
        status = "cancelled"
        raise
    finally:
        with Session(engine) as session:
            run = session.get(Run, run_id)
            run.status, run.finished_at = status, datetime.now(UTC)
            session.commit()
    return {"run_id": run_id, "skipped": sorted(skip), "symbols": results, "status": status}
