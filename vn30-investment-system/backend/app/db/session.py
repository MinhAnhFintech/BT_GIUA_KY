"""SQLite connection setup with enforced foreign keys and durable WAL mode."""

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, event

from backend.app.core.config import PROJECT_ROOT
from backend.app.db.models import ACTIVE_JOB_INDEX, ACTIVE_JOB_WHERE, Base

# Writers from the API process and a CLI refresh wait for each other instead of failing.
BUSY_TIMEOUT_MS = 30_000


def create_sqlite_engine(path: Path | None = None) -> Engine:
    """Prepare a project-local database; never writes outside the project."""
    # VN30_DB_PATH lets tests (conftest.py) keep the real research DB untouched.
    database = path or Path(os.environ.get("VN30_DB_PATH", PROJECT_ROOT / "data" / "vn30.sqlite3"))
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{database.as_posix()}",
        connect_args={"timeout": BUSY_TIMEOUT_MS / 1000, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection: object, _: object) -> None:
        """Foreign keys are off by default in SQLite and must be explicitly enabled."""
        # Let SQLAlchemy emit BEGIN itself (see on_begin) instead of pysqlite's lazy BEGIN.
        connection.isolation_level = None
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.close()

    @event.listens_for(engine, "begin")
    def on_begin(connection) -> None:
        """Take the write lock at BEGIN so two processes never interleave read-then-write.

        WAL keeps readers non-blocking; competing writers queue on busy_timeout.
        """
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def initialize_database(path: Path | None = None) -> Engine:
    """Create missing tables, then apply the additive upgrades of existing databases."""
    engine = create_sqlite_engine(path)
    Base.metadata.create_all(engine)
    _upgrade(engine)
    return engine


def _upgrade(engine: Engine) -> None:
    """Idempotent in-place upgrades (create_all never alters an existing table).

    Stage 3: jobs.cancel_requested and the one-active-job-per-kind partial unique index.
    Leftover active duplicates from before the index can only be stale (no process could
    run two), so they are marked interrupted before the index is created.
    """
    with engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(jobs)")}
        if "cancel_requested" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE jobs ADD COLUMN cancel_requested BOOLEAN NOT NULL DEFAULT 0"
            )
        indexes = {row[1] for row in connection.exec_driver_sql("PRAGMA index_list(jobs)")}
        if ACTIVE_JOB_INDEX not in indexes:
            connection.exec_driver_sql(
                f"UPDATE jobs SET status = 'interrupted', error_code = 'INTERRUPTED_ON_UPGRADE' "
                f"WHERE {ACTIVE_JOB_WHERE} AND rowid NOT IN (SELECT max(rowid) FROM jobs "
                f"WHERE {ACTIVE_JOB_WHERE} GROUP BY kind)"
            )
            connection.exec_driver_sql(
                f"CREATE UNIQUE INDEX {ACTIVE_JOB_INDEX} ON jobs (kind) WHERE {ACTIVE_JOB_WHERE}"
            )
        # Stage 4: without a changes file the coverage range was just the observation day;
        # that day is now an OBSERVED_SNAPSHOT, not VERIFIED_HISTORY.
        connection.exec_driver_sql(
            "UPDATE vn30_coverage SET verified_from = NULL, verified_to = NULL "
            "WHERE changes_file_sha256 IS NULL AND verified_from IS NOT NULL"
        )
        # Stage 5: full-text index of document pages. External-content FTS5 over
        # document_pages, kept in sync by triggers; remove_diacritics 2 lets "loi nhuan" find
        # "lợi nhuận" while snippets still show the original text.
        for statement in FTS_STATEMENTS:
            connection.exec_driver_sql(statement)


FTS_STATEMENTS = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS document_pages_fts USING fts5(text, "
    "content='document_pages', content_rowid='id', tokenize='unicode61 remove_diacritics 2')",
    "CREATE TRIGGER IF NOT EXISTS document_pages_ai AFTER INSERT ON document_pages BEGIN "
    "INSERT INTO document_pages_fts(rowid, text) VALUES (new.id, new.text); END",
    "CREATE TRIGGER IF NOT EXISTS document_pages_ad AFTER DELETE ON document_pages BEGIN "
    "INSERT INTO document_pages_fts(document_pages_fts, rowid, text) "
    "VALUES ('delete', old.id, old.text); END",
    "CREATE TRIGGER IF NOT EXISTS document_pages_au AFTER UPDATE ON document_pages BEGIN "
    "INSERT INTO document_pages_fts(document_pages_fts, rowid, text) "
    "VALUES ('delete', old.id, old.text); "
    "INSERT INTO document_pages_fts(rowid, text) VALUES (new.id, new.text); END",
)
