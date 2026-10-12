"""Prepare the SYNTHETIC database for the dashboard E2E run (never the research DB).

  python -m scripts.e2e_demo_seed <demo.sqlite3>

Starts from an empty file and stores one hostile news headline for DMA, so the E2E test
can prove that external text is shown as text (no HTML/script execution).
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

HOSTILE = (
    "DMA: <img src=x onerror=\"window.__xss='img'\"> kết quả kinh doanh "
    "<script>window.__xss='script'</script> (SYNTHETIC, kiểm thử XSS)"
)


def main(argv: list[str]) -> int:
    path = Path(argv[0]).resolve()
    real = Path(__file__).resolve().parents[1] / "data" / "vn30.sqlite3"
    if path == real.resolve():
        raise SystemExit("Refusing to seed the research database")
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    os.environ["VN30_DATA_MODE"] = "demo"
    os.environ["VN30_DEMO_DB_PATH"] = str(path)
    from backend.app.data import store
    from backend.app.data.contracts import Provenance, ProviderBatch

    assert Path(store.engine.url.database).resolve() == path
    now = datetime.now(UTC)
    item = {
        "title": HOSTILE,
        "url": "javascript:alert(1)",
        "published_at": (now - timedelta(days=1)).isoformat(),
    }
    batch = ProviderBatch(
        [item],
        Provenance("SYNTHETIC/demo", "synthetic://news/DMA/xss", now, now.date(), "0" * 63 + "1"),
        ("SYNTHETIC_DEMO_DATA",),
    )
    store.save_news(batch, "DMA")
    from sqlalchemy.orm import Session

    from backend.app.db.models import Job

    with Session(store.engine) as session:
        session.add(
            Job(
                id="11111111-1111-4111-8111-111111111111",
                kind="analysis",
                status="interrupted",
                created_at=now,
                finished_at=now,
                timing={},
                error_code="INTERRUPTED_ON_RESTART",
            )
        )
        session.commit()
    print(f"SYNTHETIC E2E DB ready: {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
