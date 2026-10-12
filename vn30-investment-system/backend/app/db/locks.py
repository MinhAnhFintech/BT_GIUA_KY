"""Single-writer lease stored in SQLite, valid across processes (API + CLI)."""

from __future__ import annotations

import os
import socket
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from backend.app.db.models import WriterLock

# A writer that stopped heart-beating this long ago (crash, killed process) is stale.
STALE_AFTER = timedelta(minutes=10)


def _pid_alive(pid: int) -> bool:
    """Liveness without sending signals (os.kill on Windows would terminate the process)."""
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFO
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _owner_dead(owner: str) -> bool:
    """A lease held by a dead process on this machine can be taken immediately."""
    host, _, rest = owner.partition(":")
    pid = rest.partition(":")[0]
    return host == socket.gethostname() and pid.isdigit() and not _pid_alive(int(pid))


class WriterBusyError(RuntimeError):
    """Another process currently holds the ingestion lease."""

    def __init__(self, owner: str, heartbeat_at: datetime):
        super().__init__(f"WRITER_BUSY owner={owner} heartbeat_at={heartbeat_at.isoformat()}")
        self.owner = owner
        self.heartbeat_at = heartbeat_at


class Lease:
    """Held lease; call ``heartbeat()`` between long steps to keep it fresh."""

    def __init__(self, engine: Engine, name: str, owner: str):
        self.engine, self.name, self.owner = engine, name, owner

    def heartbeat(self) -> None:
        with Session(self.engine) as session:
            lock = session.get(WriterLock, self.name)
            if lock is None or lock.owner != self.owner:
                raise WriterBusyError(lock.owner if lock else "?", datetime.now(UTC))
            lock.heartbeat_at = datetime.now(UTC)
            session.commit()


@contextmanager
def writer_lease(engine: Engine, name: str = "ingestion") -> Iterator[Lease]:
    """Acquire the named lease or raise ``WriterBusyError``; always released on exit."""
    owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    # BEGIN IMMEDIATE (see session.py) makes this read-check-write atomic across processes.
    with Session(engine) as session:
        lock = session.get(WriterLock, name)
        if (
            lock is not None
            and now - lock.heartbeat_at < STALE_AFTER
            and not _owner_dead(lock.owner)
        ):
            raise WriterBusyError(lock.owner, lock.heartbeat_at)
        if lock is None:
            session.add(WriterLock(name=name, owner=owner, heartbeat_at=now))
        else:
            lock.owner, lock.heartbeat_at = owner, now
        session.commit()
    try:
        yield Lease(engine, name, owner)
    finally:
        with Session(engine) as session:
            session.execute(
                delete(WriterLock).where(WriterLock.name == name, WriterLock.owner == owner)
            )
            session.commit()


def current_writer(engine: Engine, name: str = "ingestion") -> WriterLock | None:
    """The live lease holder, or None. A lease left by a killed process or one that stopped
    heart-beating is not a writer: ``writer_lease`` would take it over at once, so reporting
    it would block the UI with WRITER_BUSY forever."""
    with Session(engine) as session:
        lock = session.scalar(select(WriterLock).where(WriterLock.name == name))
    if lock is None:
        return None
    heartbeat = lock.heartbeat_at
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=UTC)
    if datetime.now(UTC) - heartbeat >= STALE_AFTER or _owner_dead(lock.owner):
        return None
    return lock
