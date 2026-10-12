"""VN30 membership refresh shared by the CLI (scripts/vn30.py) and the API.

Observing today's list and importing the reviewed-changes CSV both rebuild the
point-in-time table under the single-writer lease, like any other ingestion write.
"""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.app.core.config import PROJECT_ROOT, load_settings
from backend.app.data.universe import UniverseError, coverage, members_at, parse_changes, store
from backend.app.db.locks import writer_lease

CHANGES = PROJECT_ROOT / "data" / "vn30_changes.csv"


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def observe_current() -> tuple[list[str], date, str]:
    """Live list from the provider; falls back to today's cached observation."""
    day = today()
    if load_settings().sources["provider_source"] == "SYNTHETIC":
        from backend.app.data.demo import DEMO_SYMBOLS

        return sorted(DEMO_SYMBOLS), day, "SYNTHETIC/demo"
    cache = PROJECT_ROOT / "data" / f"universe-{day.isoformat()}.json"
    try:
        from backend.app.data.providers import VnstockUniverseProvider

        symbols = VnstockUniverseProvider().members()
        source = "vnstock/" + load_settings().sources["provider_source"].upper()
        cache.write_text(
            json.dumps(
                {"observed_on": day.isoformat(), "symbols": symbols, "source": source},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return symbols, day, source
    except Exception as exc:  # network or schema failure: use today's cache only
        if cache.exists():
            snap = json.loads(cache.read_text(encoding="utf-8"))
            return snap["symbols"], day, f"{snap.get('source')} (cache {cache.name})"
        raise UniverseError(f"Không lấy được rổ VN30 hôm nay ({type(exc).__name__})") from None


def _store(engine, current, observed_on, source, changes: Path | None):
    periods, digest = parse_changes(changes) if changes and changes.exists() else ([], None)
    gap = load_settings().data_requirements["vn30_max_review_gap_days"]
    with writer_lease(engine, name="ingestion"):
        return store(engine, current, observed_on, periods, digest, source, gap)


def import_cached_observations(engine, directory: Path = PROJECT_ROOT / "data") -> list[date]:
    """Record past days' ``universe-YYYY-MM-DD.json`` (written only by a successful live
    fetch on that day) as OBSERVED_SNAPSHOT, without touching days already stored."""
    from sqlalchemy.orm import Session

    from backend.app.data.universe import observations, record_observation

    known = {o.observed_on for o in observations(engine)}
    added = []
    with Session(engine) as session:
        for path in sorted(directory.glob("universe-*.json")):
            snap = json.loads(path.read_text(encoding="utf-8"))
            day = date.fromisoformat(snap["observed_on"])
            if day in known or path.stem != f"universe-{day.isoformat()}":
                continue
            if len(set(snap["symbols"])) != 30:
                continue  # not a complete list: never stored as a snapshot
            source = f"{snap.get('source') or 'vnstock'} (file {path.name})"
            record_observation(session, snap["symbols"], day, source, datetime.now(UTC))
            added.append(day)
        session.commit()
    return added


def refresh_membership(engine, changes: Path | None = CHANGES):
    """Observe today's VN30 list and rebuild membership with the changes file (if any)."""
    current, observed_on, source = observe_current()
    return _store(engine, current, observed_on, source, changes)


def import_changes(engine, csv_text: str, target: Path = CHANGES):
    """Validate an uploaded changes CSV, then rebuild from the last observation.

    The text is parsed from a temp file first; the stored file is replaced only if it
    parses, so a bad upload never breaks the current membership.
    """
    cov = coverage(engine)
    if cov is None:
        raise UniverseError("Chưa quan sát rổ VN30 hiện tại: hãy cập nhật rổ trước")
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "vn30_changes.csv"
        candidate.write_text(csv_text, encoding="utf-8")
        parse_changes(candidate)  # raises UniverseError with the offending row
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(csv_text, encoding="utf-8")
    current = sorted(members_at(engine, cov.observed_on))
    return _store(engine, current, cov.observed_on, "observation + vn30_changes.csv", target)
