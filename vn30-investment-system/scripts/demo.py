"""Offline SYNTHETIC demo: fills data/demo.sqlite3 (never the real research DB).

  python -m scripts.demo

Start the app on the demo DB with:  set VN30_DB_PATH=data\\demo.sqlite3  (Windows)
"""

from __future__ import annotations

import os
import sys

from backend.app.core.config import PROJECT_ROOT

DEMO_DB = PROJECT_ROOT / "data" / "demo.sqlite3"


def main() -> int:
    # Must be set before any backend module creates its engine.
    os.environ["VN30_DB_PATH"] = str(DEMO_DB)
    from datetime import date

    from backend.app.data import store
    from backend.app.data.demo import (
        DEMO_SYMBOLS,
        DemoFundamentalsProvider,
        DemoNewsProvider,
        DemoPriceProvider,
    )
    from backend.app.data.updater import DataUpdater
    from backend.app.jobs.ingest import run_refresh

    assert store.engine.url.database.endswith("demo.sqlite3")
    updater = DataUpdater()
    updater.price_provider = DemoPriceProvider()
    updater.fundamentals_provider = DemoFundamentalsProvider()
    updater.news_provider = DemoNewsProvider()
    print(f"SYNTHETIC demo -> {DEMO_DB}")
    out = run_refresh(
        store.engine,
        updater,
        list(DEMO_SYMBOLS),
        date.today(),
        on_symbol=lambda s, r, i, n: print(
            f"[{i}/{n}] {s}: "
            + (", ".join(f"{k}={v}" for k, v in r["stages"].items() if v != "OK") or "OK")
        ),
    )
    print(f"Hoàn tất run {out['run_id'][:8]} ({out['status']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
