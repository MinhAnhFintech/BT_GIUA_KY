"""Concurrent writers (API process + CLI refresh) must not raise IntegrityError.

Two independent engines on one SQLite file stand in for two OS processes.
All records are SYNTHETIC test fixtures.
"""

import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.data.contracts import Provenance, ProviderBatch
from backend.app.db.models import FundamentalValue, PriceBar, WriterLock
from backend.app.db.session import create_sqlite_engine, initialize_database


def _price_batch(days=30):
    now = datetime.now(UTC)
    records = [
        {
            "time": (date(2026, 1, 1) + timedelta(days=i)).isoformat(),
            "open": 10,
            "high": 11,
            "low": 9,
            "close": 10,
            "volume": 100,
        }
        for i in range(days)
    ]
    return ProviderBatch(
        records, Provenance("vnstock/VCI", "SYNTHETIC", now, date(2026, 2, 1), "b" * 64)
    )


def test_same_price_payload_saved_concurrently_by_two_processes(tmp_path, monkeypatch):
    from backend.app.data import store

    path = tmp_path / "shared.sqlite3"
    initialize_database(path)
    engines = [create_sqlite_engine(path), create_sqlite_engine(path)]
    batch, errors = _price_batch(), []

    def writer(engine):
        try:
            # Each thread uses its own engine, like a separate process would.
            for _ in range(5):
                store.save_prices("FPT", batch, db=engine)
        except Exception as exc:  # pragma: no cover - failure path is the assertion
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(e,)) for e in engines]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with Session(engines[0]) as session:
        assert session.scalar(select(func.count()).select_from(PriceBar)) == 30


def test_fundamental_vintage_saved_twice_is_idempotent(tmp_path, monkeypatch):
    from backend.app.data import store

    engine = initialize_database(tmp_path / "f.sqlite3")
    monkeypatch.setattr(store, "engine", engine)
    now = datetime.now(UTC)
    batch = ProviderBatch(
        [{"item": "SYNTHETIC ROE", "statement": "ratio", "unit": "ratio", "2026-Q2": 0.1}],
        Provenance("vnstock/VCI", "SYNTHETIC", now, date(2026, 10, 10), "c" * 64),
    )
    store.save_fundamentals("FPT", batch)
    store.save_fundamentals("FPT", batch)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(FundamentalValue)) == 1


def test_writer_lease_blocks_second_writer_and_is_released(tmp_path):
    from backend.app.db.locks import WriterBusyError, current_writer, writer_lease

    path = tmp_path / "lease.sqlite3"
    initialize_database(path)
    first, second = create_sqlite_engine(path), create_sqlite_engine(path)
    with writer_lease(first):
        with pytest.raises(WriterBusyError):
            with writer_lease(second):
                pass
    assert current_writer(first) is None
    with writer_lease(second):
        assert current_writer(first) is not None


def test_lease_of_dead_local_process_is_taken_over_immediately(tmp_path):
    import socket
    import subprocess
    import sys

    from backend.app.db.locks import writer_lease

    finished = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    )
    dead_pid = int(finished.stdout)
    engine = initialize_database(tmp_path / "dead.sqlite3")
    with Session(engine) as session:
        session.add(
            WriterLock(
                name="ingestion",
                owner=f"{socket.gethostname()}:{dead_pid}:deadbeef",
                heartbeat_at=datetime.now(UTC),  # fresh heartbeat, but the process is gone
            )
        )
        session.commit()
    from backend.app.db.locks import current_writer

    # Regression 12/10: a killed refresh left its row; the API kept answering WRITER_BUSY.
    assert current_writer(engine) is None
    with writer_lease(engine) as lease:
        assert lease.owner.split(":")[1] == str(__import__("os").getpid())
        assert current_writer(engine).owner == lease.owner


def test_lease_of_live_process_is_respected(tmp_path):
    import os
    import socket

    from backend.app.db.locks import WriterBusyError, writer_lease

    engine = initialize_database(tmp_path / "live.sqlite3")
    with Session(engine) as session:
        session.add(
            WriterLock(
                name="ingestion",
                owner=f"{socket.gethostname()}:{os.getppid()}:alive",
                heartbeat_at=datetime.now(UTC),
            )
        )
        session.commit()
    with pytest.raises(WriterBusyError):
        with writer_lease(engine):
            pass


def test_stale_writer_lease_is_taken_over(tmp_path):
    from backend.app.db.locks import STALE_AFTER, writer_lease

    engine = initialize_database(tmp_path / "stale.sqlite3")
    with Session(engine) as session:
        session.add(
            WriterLock(
                name="ingestion",
                owner="crashed-process",
                heartbeat_at=datetime.now(UTC) - STALE_AFTER - timedelta(seconds=1),
            )
        )
        session.commit()
    with writer_lease(engine) as lease:
        assert lease.owner != "crashed-process"
