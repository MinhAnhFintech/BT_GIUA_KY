"""Data mode of the running process: real research data or the SYNTHETIC demo.

The demo uses its own database (``data/demo.sqlite3``), fictitious tickers and the
SYNTHETIC providers; it never touches the real research database. The mode is switched
from the UI (POST /api/mode) and defaults to ``VN30_DATA_MODE`` (real when unset).
"""

from __future__ import annotations

import os
from pathlib import Path

REAL = "real"
DEMO = "demo"
MODES = (REAL, DEMO)

_state = {"mode": os.environ.get("VN30_DATA_MODE", REAL)}
if _state["mode"] not in MODES:
    raise ValueError(f"VN30_DATA_MODE must be one of {MODES}")


def current() -> str:
    return _state["mode"]


def set_current(mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    _state["mode"] = mode


def demo_db_path() -> Path:
    from backend.app.core.config import PROJECT_ROOT

    return Path(os.environ.get("VN30_DEMO_DB_PATH", PROJECT_ROOT / "data" / "demo.sqlite3"))


def real_db_path() -> Path:
    from backend.app.core.config import PROJECT_ROOT

    return Path(os.environ.get("VN30_DB_PATH", PROJECT_ROOT / "data" / "vn30.sqlite3"))
