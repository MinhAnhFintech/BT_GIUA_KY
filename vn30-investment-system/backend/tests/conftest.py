"""Test isolation: no test may read or write the real research database.

VN30_DB_PATH is set before any backend module creates its module-level engine.
"""

import os
import tempfile
from pathlib import Path

_TEST_DB = Path(tempfile.mkdtemp(prefix="vn30-tests-")) / "test.sqlite3"
os.environ["VN30_DB_PATH"] = str(_TEST_DB)

REAL_DB = Path(__file__).resolve().parents[2] / "data" / "vn30.sqlite3"


def pytest_sessionstart(session):
    from backend.app.data import store

    assert Path(store.engine.url.database).resolve() != REAL_DB.resolve(), (
        "Tests must not use the real research database"
    )
