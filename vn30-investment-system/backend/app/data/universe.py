"""Point-in-time VN30 membership: observed snapshots + verified history from a changes file.

Two kinds of evidence, never mixed (principle 4):

* ``OBSERVED_SNAPSHOT``: the list seen from the source on a given day, valid for that day
  only. Every observed day is kept; days between observations are never inferred.
* ``VERIFIED_HISTORY``: membership rebuilt backwards from the latest observation through
  ``vn30_changes.csv``.

``vn30_changes.csv`` (one row per symbol swap; a review without swaps is one row with
empty symbol_in/symbol_out):

    period,effective_date,symbol_in,symbol_out,hose_notice_url,verified
    2026-H1,2026-02-02,ABC,XYZ,https://www.hsx.vn/...,true
    2025-H2,2025-08-04,,,https://www.hsx.vn/...,true

Walking backwards from the observed list, each review period undoes its swaps. The
membership is *verified* only back to the oldest review reached through an unbroken
chain of verified periods with no gap longer than ``max_review_gap_days`` (VN30 is
reviewed in January and July). Earlier dates are never assumed. Without the file there is
no verified history at all: only the observed days are usable.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.db.models import Vn30Constituent, Vn30Coverage, Vn30Observation

OBSERVED_SNAPSHOT = "OBSERVED_SNAPSHOT"
VERIFIED_HISTORY = "VERIFIED_HISTORY"

SYMBOL = re.compile(r"^[A-Z][A-Z0-9]{2,4}$")
REQUIRED = ("period", "effective_date", "symbol_in", "symbol_out", "hose_notice_url", "verified")
TRUE, FALSE = {"true", "1", "yes", "y", "x"}, {"false", "0", "no", "n", ""}


class UniverseError(ValueError):
    """Invalid changes file or membership request outside the verified range."""


@dataclass(frozen=True)
class Membership:
    """Members on one day and the evidence behind them."""

    day: date
    symbols: frozenset[str]
    basis: str  # OBSERVED_SNAPSHOT | VERIFIED_HISTORY
    source: str


@dataclass
class ReviewPeriod:
    period: str
    effective_date: date
    added: set[str] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)
    verified: bool = True


def parse_changes(path: Path) -> tuple[list[ReviewPeriod], str]:
    """Validate the changes file; every problem is reported with its line number."""
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    reader = csv.DictReader(raw.decode("utf-8-sig").splitlines())
    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise UniverseError(f"Thiếu cột: {', '.join(missing)}")
    periods: dict[str, ReviewPeriod] = {}
    errors = []
    for line, row in enumerate(reader, start=2):
        name = (row["period"] or "").strip()
        try:
            effective = date.fromisoformat((row["effective_date"] or "").strip())
        except ValueError:
            errors.append(f"dòng {line}: effective_date phải dạng YYYY-MM-DD")
            continue
        flag = (row["verified"] or "").strip().lower()
        if flag not in TRUE | FALSE:
            errors.append(f"dòng {line}: verified phải là true/false")
            continue
        added = (row["symbol_in"] or "").strip().upper()
        removed = (row["symbol_out"] or "").strip().upper()
        for value in (added, removed):
            if value and not SYMBOL.match(value):
                errors.append(f"dòng {line}: mã không hợp lệ '{value}'")
        if bool(added) != bool(removed):
            errors.append(f"dòng {line}: mỗi dòng thay đổi cần cả symbol_in và symbol_out")
        url = (row["hose_notice_url"] or "").strip()
        if flag in TRUE and not url.startswith("http"):
            errors.append(f"dòng {line}: dòng verified cần link thông báo HoSE")
        period = periods.setdefault(name, ReviewPeriod(name, effective))
        if period.effective_date != effective:
            errors.append(f"dòng {line}: kỳ {name} có hai ngày hiệu lực khác nhau")
        if added:
            period.added.add(added)
            period.removed.add(removed)
        if url:
            period.urls.add(url)
        period.verified &= flag in TRUE
    for period in periods.values():
        if period.added & period.removed:
            errors.append(f"kỳ {period.period}: một mã vừa vào vừa ra")
    if errors:
        raise UniverseError("; ".join(errors))
    return sorted(periods.values(), key=lambda p: p.effective_date, reverse=True), digest


def rebuild(
    current: list[str],
    observed_on: date,
    periods: list[ReviewPeriod],
    max_review_gap_days: int = 200,
) -> tuple[list[tuple[str, date | None, date | None, bool]], date, list[str]]:
    """Return (symbol, from, to, verified) intervals, verified_from and notes.

    Intervals are expressed between known review dates; open ends are None.
    """
    members = set(current)
    if len(members) != 30 or len(current) != 30:
        raise UniverseError(f"Danh sách hiện tại phải có đúng 30 mã khác nhau ({len(members)})")
    notes: list[str] = []
    applicable = [p for p in periods if p.effective_date <= observed_on]
    if not applicable:
        notes.append("Chưa có vn30_changes.csv: chỉ biết thành phần tại ngày quan sát")
        return [(s, observed_on, None, True) for s in sorted(members)], observed_on, notes
    if len(applicable) < len(periods):
        notes.append("Bỏ qua kỳ có ngày hiệu lực sau ngày quan sát")
    # Segments newest -> oldest: (start, end, members, verified)
    segments: list[tuple[date | None, date | None, set[str], bool]] = []
    end: date | None = None
    chain_ok = True
    previous_effective = observed_on
    verified_from = observed_on
    for period in applicable:
        if not period.added <= members:
            raise UniverseError(
                f"Kỳ {period.period}: mã vào {sorted(period.added - members)} "
                "không có trong rổ sau kỳ đó"
            )
        if period.removed & members:
            raise UniverseError(
                f"Kỳ {period.period}: mã ra {sorted(period.removed & members)} vẫn nằm trong rổ"
            )
        gap = (previous_effective - period.effective_date).days
        if gap > max_review_gap_days:
            chain_ok = False
            notes.append(
                f"Khoảng trống {gap} ngày trước {previous_effective}: có thể thiếu một kỳ rà soát"
            )
        chain_ok &= period.verified
        if chain_ok:
            verified_from = period.effective_date
        segments.append((period.effective_date, end, set(members), chain_ok))
        members = (members - period.added) | period.removed
        end = period.effective_date - timedelta(days=1)
        previous_effective = period.effective_date
    segments.append((None, end, set(members), False))

    intervals = []
    for symbol in sorted({s for _, _, m, _ in segments for s in m}):
        run: list | None = None  # [start, stop, verified]
        # Oldest -> newest; merge adjacent segments only when verification status matches,
        # so an unverified older stretch never taints a verified newer one.
        for start, stop, mem, verified in reversed(segments):
            if symbol in mem and run is not None and run[2] == verified:
                run[1] = stop
                continue
            if run is not None:
                intervals.append((symbol, *run))
                run = None
            if symbol in mem:
                run = [start, stop, verified]
        if run is not None:
            intervals.append((symbol, *run))
    return intervals, verified_from, notes


def record_observation(session: Session, symbols, observed_on: date, source: str, now) -> None:
    """Keep one OBSERVED_SNAPSHOT per day; re-observing the same day replaces that day only."""
    ordered = sorted(set(symbols))
    digest = hashlib.sha256(",".join(ordered).encode()).hexdigest()
    row = session.scalar(select(Vn30Observation).where(Vn30Observation.observed_on == observed_on))
    if row is None:
        session.add(
            Vn30Observation(
                observed_on=observed_on,
                symbols=ordered,
                source=source,
                symbols_sha256=digest,
                observed_at=now,
            )
        )
    else:
        row.symbols, row.source, row.symbols_sha256, row.observed_at = (
            ordered,
            source,
            digest,
            now,
        )


def observations(engine) -> list[Vn30Observation]:
    with Session(engine) as session:
        rows = session.scalars(select(Vn30Observation).order_by(Vn30Observation.observed_on)).all()
        session.expunge_all()
        return list(rows)


def store(engine, current, observed_on, periods, digest, source, max_gap=200) -> Vn30Coverage:
    """Record today's OBSERVED_SNAPSHOT and rebuild the VERIFIED_HISTORY from the changes file."""
    intervals, verified_from, notes = rebuild(current, observed_on, periods, max_gap)
    now = datetime.now(UTC)
    with Session(engine) as session:
        record_observation(session, current, observed_on, source, now)
        session.execute(delete(Vn30Constituent))
        for symbol, start, stop, verified in intervals:
            session.add(
                Vn30Constituent(
                    symbol=symbol,
                    # Unknown start before the oldest review is stored as date.min.
                    effective_from=start or date.min,
                    effective_to=stop,
                    source=source,
                    verified=verified,
                    imported_at=now,
                )
            )
        has_history = digest is not None and verified_from < observed_on
        coverage = Vn30Coverage(
            # VERIFIED_HISTORY range only; NULL without a changes file reaching back.
            verified_from=verified_from if has_history else None,
            verified_to=observed_on if has_history else None,
            observed_on=observed_on,
            changes_file_sha256=digest,
            notes=notes,
            imported_at=now,
        )
        session.add(coverage)
        session.commit()
        session.refresh(coverage)
        session.expunge(coverage)
        return coverage


def coverage(engine) -> Vn30Coverage | None:
    with Session(engine) as session:
        row = session.scalar(select(Vn30Coverage).order_by(Vn30Coverage.id.desc()).limit(1))
        if row is not None:
            session.expunge(row)
        return row


def membership(engine, day: date) -> Membership:
    """Members on ``day`` from an observation of that exact day or the verified history.

    Anything else is refused: a snapshot is never carried to another day.
    """
    with Session(engine) as session:
        seen = session.scalar(select(Vn30Observation).where(Vn30Observation.observed_on == day))
        if seen is not None:
            return Membership(day, frozenset(seen.symbols), OBSERVED_SNAPSHOT, seen.source)
    cov = coverage(engine)
    if cov is None and not observations(engine):
        raise UniverseError("Chưa có dữ liệu rổ VN30. Chạy: python -m scripts.vn30 observe")
    if cov is not None and cov.verified_from and cov.verified_from <= day <= cov.verified_to:
        symbols = _intervals_on(engine, day, verified_only=True)
        if symbols:
            return Membership(day, frozenset(symbols), VERIFIED_HISTORY, "vn30_changes.csv")
    days = ", ".join(o.observed_on.isoformat() for o in observations(engine)) or "không có"
    history = (
        f"lịch sử đã xác minh {cov.verified_from} → {cov.verified_to}"
        if cov is not None and cov.verified_from
        else "chưa có lịch sử đã xác minh (vn30_changes.csv)"
    )
    raise UniverseError(
        f"{day}: không có ảnh chụp rổ đúng ngày này (đã quan sát: {days}) và {history}; "
        "không suy rổ từ ngày khác"
    )


def members_at(engine, day: date, verified_only: bool = True) -> set[str]:
    """VN30 members on ``day`` (see ``membership``); verified_only=False also returns the
    reconstructed, unverified intervals (display only, never used for scoring)."""
    if verified_only:
        return set(membership(engine, day).symbols)
    if coverage(engine) is None:
        raise UniverseError("Chưa có dữ liệu rổ VN30. Chạy: python -m scripts.vn30 observe")
    return _intervals_on(engine, day, verified_only=False)


def _intervals_on(engine, day: date, verified_only: bool) -> set[str]:
    with Session(engine) as session:
        rows = session.scalars(
            select(Vn30Constituent).where(
                Vn30Constituent.effective_from <= day,
                (Vn30Constituent.effective_to.is_(None)) | (Vn30Constituent.effective_to >= day),
            )
        ).all()
    return {r.symbol for r in rows if r.verified or not verified_only}
