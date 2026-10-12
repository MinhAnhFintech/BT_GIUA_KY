"""Package the real research DB as a dated, hashed snapshot for internal use.

  python -m scripts.snapshot_db       # -> data/snapshots/vn30-<data date>.zip

Uses SQLite's online backup so the copy is consistent even while a refresh writes.
The data belongs to its third-party source (Vietcap via vnstock); no redistribution
permission was found (checked 2026-10-10), so the archive is gitignored and must stay
within the study group.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from backend.app.core.config import PROJECT_ROOT, load_settings
from backend.app.data import store

NOTICE = """\
VN30 research DB snapshot — INTERNAL USE ONLY

Data: Vietcap (VCI) via the vnstock library (software licence license-2026.09, which does
NOT grant rights to third-party data). Vietcap's published terms (checked 2026-10-10) give
no permission to redistribute market data. Keep this file inside the study group; do not
publish it. Ask Vietcap in writing before sharing it more widely.

Not investment advice. Figures may be incomplete or revised by the source.
"""

TABLES = (
    "price_bars",
    "fundamental_values",
    "news_items",
    "source_fetches",
    "vn30_constituents",
    "vn30_coverage",
    "data_quality_issues",
    "runs",
    "run_logs",
)


def main() -> int:
    database = Path(store.engine.url.database)
    if database.name != "vn30.sqlite3":
        print(f"Từ chối: chỉ đóng gói DB nghiên cứu thật, không phải {database.name}")
        return 2
    out_dir = PROJECT_ROOT / "data" / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "vn30.sqlite3"
        # closing() matters: sqlite3's own context manager only commits, and Windows
        # cannot delete the temp copy while a connection still holds it open.
        with closing(sqlite3.connect(database)) as src, closing(sqlite3.connect(copy)) as dst:
            src.backup(dst)
        with closing(sqlite3.connect(copy)) as db:
            counts = {t: db.execute(f"select count(*) from {t}").fetchone()[0] for t in TABLES}
            price_date = db.execute("select max(as_of_date) from price_bars").fetchone()[0]
            quarter = db.execute(
                "select max(period_end) from fundamental_values where period_type='quarter'"
            ).fetchone()[0]
            synthetic = db.execute(
                "select count(*) from price_bars where source like 'SYNTHETIC%'"
            ).fetchone()[0]
            sources = [r[0] for r in db.execute("select distinct source from price_bars")]
        if synthetic:
            print("Từ chối: DB có dữ liệu SYNTHETIC lẫn vào dữ liệu thật")
            return 3
        digest = hashlib.sha256(copy.read_bytes()).hexdigest()
        manifest = {
            "data_as_of_price_date": price_date,
            "latest_financial_quarter_end": quarter,
            "created_at": datetime.now(UTC).isoformat(),
            "sqlite_sha256": digest,
            "row_counts": counts,
            "price_sources": sources,
            "config_hash": load_settings().config_hash,
            "usage": "internal study use only; see NOTICE.txt",
        }
        target = out_dir / f"vn30-{price_date}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(copy, "vn30.sqlite3")
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            archive.writestr("NOTICE.txt", NOTICE)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"-> {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
