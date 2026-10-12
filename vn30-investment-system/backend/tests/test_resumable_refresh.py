"""An interrupted refresh resumes and skips finished symbols. SYNTHETIC updater only."""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Run, RunLog
from backend.app.db.session import initialize_database
from backend.app.jobs.ingest import (
    completed_symbols,
    mark_stale_runs_interrupted,
    resumable_run,
    run_refresh,
)

SYMBOLS = ["TAA", "TAB", "TAC", "TAD"]


class FakeUpdater:
    """Fails once at ``crash_at``; records which symbols it was asked to fetch."""

    def __init__(self, crash_at=None):
        self.crash_at, self.calls = crash_at, []

    def refresh_symbol(self, symbol, as_of):
        self.calls.append(symbol)
        if symbol == self.crash_at:
            raise RuntimeError("SYNTHETIC network crash")
        return {
            "symbol": symbol,
            "stages": {"prices": "OK", "news": "OK"},
            "timing": {"prices": 0.5, "news": 0.25},
            "details": {"news": {"status": "NO_NEWS", "records": 0}},
        }


def test_failed_run_resumes_without_refetching_finished_symbols(tmp_path):
    engine = initialize_database(tmp_path / "r.sqlite3")
    with pytest.raises(RuntimeError):
        run_refresh(engine, FakeUpdater(crash_at="TAC"), SYMBOLS, date(2026, 10, 10))
    previous = resumable_run(engine)
    assert previous.status == "failed"
    assert completed_symbols(engine, previous.id) == {"TAA", "TAB"}

    second = FakeUpdater()
    out = run_refresh(engine, second, SYMBOLS, date(2026, 10, 10), resume_from=previous.id)
    assert second.calls == ["TAC", "TAD"]
    assert out["skipped"] == ["TAA", "TAB"]
    with Session(engine) as session:
        run = session.get(Run, out["run_id"])
        assert run.status == "completed" and float(run.progress) == 1.0
        logs = session.scalars(select(RunLog).where(RunLog.run_id == out["run_id"])).all()
    # Per-stage timings are logged, and NO_NEWS is kept distinct from a failure.
    assert {(log.symbol, log.stage, log.status) for log in logs} >= {
        ("TAC", "prices", "OK"),
        ("TAC", "news", "NO_NEWS"),
        ("TAC", "symbol_done", "OK"),
    }
    # Regression: the finished resume supersedes the failed run; nothing left to resume.
    assert resumable_run(engine) is None


def test_runs_left_running_are_marked_interrupted(tmp_path):
    engine = initialize_database(tmp_path / "s.sqlite3")
    with Session(engine) as session:
        from datetime import UTC, datetime

        session.add(
            Run(
                id="stuck",
                kind="refresh",
                as_of_date=date(2026, 10, 10),
                symbols=SYMBOLS,
                status="running",
                progress=0.5,
                config_hash="x",
                started_at=datetime.now(UTC),
            )
        )
        session.commit()
    assert mark_stale_runs_interrupted(engine) == 1
    assert resumable_run(engine).id == "stuck"
