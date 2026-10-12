"""SQLite ingestion retaining source timestamps and immutable response vintages."""

from __future__ import annotations

import calendar
import hashlib
import math
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.app.core.mode import DEMO as _DEMO
from backend.app.core.mode import current as _mode
from backend.app.core.mode import demo_db_path as _demo_path
from backend.app.db.models import FundamentalValue, NewsItem, PriceBar, SourceFetch, Stock
from backend.app.db.session import initialize_database


def _demo_mode() -> bool:
    return _mode() == _DEMO


engine = initialize_database(_demo_path() if _demo_mode() else None)
# v3: ratio periods sorted newest-first with verified units; v2 checks may hold 2018 ratios.
# v4: 24-quarter history for the illustrative backtest.
# v5: duplicated statement labels kept as distinct metrics (v4 merged them for banks).
FINANCIAL_CACHE_VERSION = "financial-cache-v5"
# Vintages comparable for restatement checks: correct period selection AND distinct labels.
VALID_FINANCIAL_VINTAGES = ("financial-cache-v5",)


def _stock(session, symbol):
    session.execute(
        sqlite_insert(Stock)
        .values(symbol=symbol, sector="Unknown")
        .on_conflict_do_nothing(index_elements=["symbol"])
    )


def _audit(batch):
    return vars(batch.provenance)


def _timestamp(value):
    if value is None or pd.isna(value):
        return None
    try:
        ts = pd.Timestamp(value)
        return (
            ts.tz_localize("Asia/Ho_Chi_Minh").to_pydatetime().astimezone(UTC)
            if ts.tzinfo is None
            else ts.to_pydatetime().astimezone(UTC)
        )
    except (ValueError, TypeError):
        return None


def _source_name(source):
    if source.startswith(("vnstock/", "SYNTHETIC")):
        return source if "/" in source else source + "/demo"
    return "vnstock/" + source.upper()


def get_latest_price_date(symbol, source=None):
    with Session(engine) as session:
        stmt = select(func.max(PriceBar.as_of_date)).where(PriceBar.symbol == symbol)
        if source is not None:
            stmt = stmt.where(PriceBar.source == _source_name(source))
        return session.scalar(stmt)


def get_earliest_price_date(symbol, source=None):
    with Session(engine) as session:
        stmt = select(func.min(PriceBar.as_of_date)).where(PriceBar.symbol == symbol)
        if source is not None:
            stmt = stmt.where(PriceBar.source == _source_name(source))
        return session.scalar(stmt)


def price_backfill_done(symbol, source, history_start):
    """True once older history back to ``history_start`` was requested from the source.

    A newly listed stock has no older bars, so "earliest stored date" alone would
    trigger the same backfill on every refresh.
    """
    with Session(engine) as session:
        return (
            session.scalar(
                select(SourceFetch.id).where(
                    SourceFetch.kind == "prices_backfill",
                    SourceFetch.symbol == symbol,
                    SourceFetch.source == _source_name(source),
                    SourceFetch.as_of_date <= history_start,
                )
            )
            is not None
        )


def mark_price_backfill(symbol, source, history_start, records, note=None):
    with Session(engine) as session:
        session.add(
            SourceFetch(
                kind="prices_backfill",
                symbol=symbol,
                schema_version="prices-backfill-v1",
                unit_metadata={"records": records, **({"note": note} if note else {})},
                source=_source_name(source),
                source_url="backfill-marker",
                fetched_at=datetime.now(UTC),
                as_of_date=history_start,
                payload_sha256=hashlib.sha256(
                    f"{symbol}:{source}:{history_start}".encode()
                ).hexdigest(),
            )
        )
        session.commit()


def latest_financial_fetch(symbol, kind, period, source):
    """Latest successful check for one statement/period/source, including unchanged data."""
    with Session(engine) as session:
        return session.scalar(
            select(SourceFetch)
            .where(
                SourceFetch.symbol == symbol,
                SourceFetch.kind == f"fundamentals_{period}_{kind}",
                SourceFetch.source == _source_name(source),
                SourceFetch.schema_version == FINANCIAL_CACHE_VERSION,
            )
            .order_by(SourceFetch.fetched_at.desc())
            .limit(1)
        )


def save_financial_fetch(symbol, kind, period, batch, latest_period):
    with Session(engine) as session:
        session.add(
            SourceFetch(
                symbol=symbol,
                kind=f"fundamentals_{period}_{kind}",
                schema_version=FINANCIAL_CACHE_VERSION,
                unit_metadata={"latest_period": latest_period, "records": len(batch.records)},
                **_audit(batch),
            )
        )
        session.commit()


_PRICE_KEY = ["symbol", "as_of_date", "source", "payload_sha256"]
_FUNDAMENTAL_KEY = ["symbol", "period_end", "period_type", "metric", "source", "revision"]


def _upsert(session, model, rows, key):
    """INSERT ... ON CONFLICT DO NOTHING: an identical vintage saved concurrently is a no-op.

    Chunked to stay under SQLite's bound-parameter limit.
    """
    if not rows:
        return
    size = max(1, 30_000 // len(rows[0]))
    for i in range(0, len(rows), size):
        session.execute(
            sqlite_insert(model)
            .values(rows[i : i + size])
            .on_conflict_do_nothing(index_elements=key)
        )


def save_prices(symbol, batch, db=None):
    rows = {}
    with Session(db or engine) as session:
        _stock(session, symbol)
        for row in batch.records:
            ts = _timestamp(row.get("time", row.get("date")))
            if ts is None:
                continue
            try:
                values = {k: float(row[k]) for k in ("open", "high", "low", "close", "volume")}
            except (KeyError, TypeError, ValueError):
                continue
            if not all(math.isfinite(v) for v in values.values()):
                continue
            if (
                min(values[k] for k in ("open", "high", "low", "close")) <= 0
                or values["volume"] < 0
            ):
                continue
            if values["high"] < max(values["open"], values["close"], values["low"]) or values[
                "low"
            ] > min(values["open"], values["close"]):
                continue
            audit = _audit(batch).copy()
            audit["as_of_date"] = ts.astimezone(
                __import__("datetime").timezone(timedelta(hours=7))
            ).date()
            # A repeated session inside one payload keeps the last row.
            rows[audit["as_of_date"]] = dict(
                symbol=symbol,
                **values,
                **audit,
                price_unit=row.get("price_unit", "SOURCE_NATIVE_UNVERIFIED"),
                available_at=batch.provenance.fetched_at,
                adjustment_verified=False,
                suspended=False,
            )
        _upsert(session, PriceBar, list(rows.values()), _PRICE_KEY)
        session.commit()


def _row_label(row):
    # NaN is truthy, so `a or b` would store the label "nan".
    names = (
        (row.get("item_en"), row.get("item"), row.get("item_id"))
        if row.get("statement") == "ratio"
        else (row.get("item"), row.get("item_en"), row.get("item_id"))
    )
    return next((_text(name) for name in names if _text(name)), None)


def unique_labels(records):
    """One distinct metric label per source row.

    VCI bank balance sheets reuse a Vietnamese label for different lines (e.g. the net and
    gross "Chứng khoán kinh doanh"); keying by label alone silently merged them. Unique
    labels stay unchanged; repeated ones get the English name, then item_id and position.
    """
    base = [_row_label(r) for r in records]
    counts = pd.Series([b for b in base if b]).value_counts()
    labels, seen = [], {}
    for row, label in zip(records, base, strict=True):
        if label and counts.get(label, 0) > 1:
            detail = _text(row.get("item_en")) or _text(row.get("item_id")) or "?"
            label = f"{label} [{detail}]"
            seen[label] = seen.get(label, 0) + 1
            if seen[label] > 1:
                label = f"{label} #{seen[label]}"
        labels.append(label)
    return labels


def save_fundamentals(symbol, batch):
    rows = {}
    labels = unique_labels(batch.records)
    with Session(engine) as session:
        _stock(session, symbol)
        for row, label in zip(batch.records, labels, strict=True):
            year = row.get("yearReport", row.get("year"))
            quarter = row.get("lengthReport", row.get("quarter"))
            normalized = []
            if year is not None and pd.notna(year):
                y = int(year)
                q = int(quarter) if quarter is not None and pd.notna(quarter) else 0
                month = q * 3 if 1 <= q <= 4 else 12
                end = date(y, month, calendar.monthrange(y, month)[1])
                normalized = [
                    (str(k), v, end, "quarter" if 1 <= q <= 4 else "year")
                    for k, v in row.items()
                    if k
                    not in (
                        "yearReport",
                        "year",
                        "lengthReport",
                        "quarter",
                        "symbol",
                        "statement",
                        "unit",
                        "original_unit",
                    )
                ]
            elif _text(row.get("item_en")) or _text(row.get("item")):
                for k, v in row.items():
                    try:
                        if len(str(k)) == 4 and str(k).isdigit():
                            normalized.append((str(label), v, date(int(k), 12, 31), "year"))
                            continue
                        y, q = str(k).split("-Q")
                        month = int(q) * 3
                        normalized.append(
                            (
                                str(label),
                                v,
                                date(int(y), month, calendar.monthrange(int(y), month)[1]),
                                "quarter",
                            )
                        )
                    except (ValueError, TypeError):
                        continue
            for metric, value, end, period in normalized:
                # Persist explicit source NULLs as a new vintage so old SDK-filled zeros
                # cannot remain current after a corrected refresh.
                if value is None or pd.isna(value):
                    value = None
                else:
                    try:
                        value = float(value)
                    except (ValueError, TypeError):
                        continue
                    if not math.isfinite(value):
                        value = None
                metric = str(row.get("statement", "ratio")) + ":" + metric
                rows[(metric, end, period)] = dict(
                    symbol=symbol,
                    metric=metric,
                    value=value,
                    period_end=end,
                    period_type=period,
                    unit=_metric_unit(row, metric),
                    original_unit=str(row.get("original_unit") or _metric_unit(row, metric)),
                    published_at=batch.provenance.fetched_at,
                    available_at=batch.provenance.fetched_at,
                    publication_inferred=True,
                    vintage_verified=False,
                    revision=batch.provenance.payload_sha256,
                    missing_reason="SOURCE_VALUE_MISSING" if value is None else None,
                    **_audit(batch),
                )
        _upsert(session, FundamentalValue, list(rows.values()), _FUNDAMENTAL_KEY)
        session.commit()


def _text(value):
    """Return a stripped label, treating None/NaN/blank as missing."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    return text or None


def _metric_unit(row, label):
    explicit = row.get("unit")
    if explicit in {
        "SOURCE_NATIVE_UNVERIFIED",
        "ratio",
        "percent",
        "multiple",
        "VND",
        "million_VND",
        "billion_VND",
        "days",
        "shares",
    }:
        return explicit
    # Printed labels are not units: VCI labels "ROE (%)" but returns a fraction (0.179).
    # Only an explicit currency scale in the label is accepted.
    if "Bn. VND" in label:
        return "billion_VND"
    return "SOURCE_NATIVE_UNVERIFIED"


def save_news_check(symbol, batch, status):
    """A completed news query for one symbol: status OK (items) or NO_NEWS (empty window)."""
    with Session(engine) as session:
        audit = _audit(batch).copy()
        audit["payload_sha256"] = hashlib.sha256(
            f"news-check:{symbol}:{batch.provenance.fetched_at.isoformat()}".encode()
        ).hexdigest()
        session.add(
            SourceFetch(
                kind="news_check",
                symbol=symbol,
                schema_version="news-check-v1",
                unit_metadata={"status": status, "records": len(batch.records)},
                **audit,
            )
        )
        session.commit()


def latest_news_check(symbol, known_at=None, source=None):
    """Most recent completed news query for the symbol, or None if never checked."""
    with Session(engine) as session:
        stmt = select(SourceFetch).where(
            SourceFetch.kind == "news_check", SourceFetch.symbol == symbol
        )
        if known_at is not None:
            stmt = stmt.where(SourceFetch.fetched_at <= known_at)
        if source is not None:
            stmt = stmt.where(SourceFetch.source == _source_name(source))
        row = session.scalar(stmt.order_by(SourceFetch.fetched_at.desc()).limit(1))
        if row is not None:
            session.expunge(row)
        return row


def save_news(batch, symbol):
    with Session(engine) as session:
        for row in batch.records:
            title = row.get("title", row.get("newsTitle", row.get("news_title")))
            url = row.get("url", row.get("newsUrl", row.get("news_url", "")))
            published = _timestamp(
                row.get(
                    "published_at",
                    row.get(
                        "publishDate",
                        row.get("publish_time", row.get("publishTime", row.get("public_date"))),
                    ),
                )
            )
            if not title or published is None:
                continue
            digest = hashlib.sha256((str(title) + str(url)).encode()).hexdigest()
            existing = session.scalar(select(NewsItem).where(NewsItem.dedup_hash == digest))
            if existing:
                if symbol not in existing.symbols:
                    existing.symbols = existing.symbols + [symbol]
            else:
                existing = NewsItem(
                    dedup_hash=digest,
                    title=str(title),
                    url=str(url),
                    published_at=published,
                    available_at=max(published, batch.provenance.fetched_at),
                    symbols=[symbol],
                    timestamp_verified=False,
                    **_audit(batch),
                )
                session.add(existing)
                session.flush()
            association = session.scalar(
                select(SourceFetch).where(
                    SourceFetch.kind == "news_symbol",
                    SourceFetch.symbol == symbol,
                    SourceFetch.payload_sha256 == digest,
                    SourceFetch.source == batch.provenance.source,
                )
            )
            if association is None:
                audit = _audit(batch).copy()
                audit["payload_sha256"] = digest
                session.add(
                    SourceFetch(
                        kind="news_symbol",
                        symbol=symbol,
                        schema_version="news-association-v1",
                        unit_metadata={"news_id": existing.id},
                        **audit,
                    )
                )
        session.commit()


def get_prices(symbol, start, end, known_at=None, source=None):
    with Session(engine) as session:
        stmt = select(PriceBar).where(
            PriceBar.symbol == symbol, PriceBar.as_of_date >= start, PriceBar.as_of_date <= end
        )
        if known_at is not None:
            stmt = stmt.where(PriceBar.available_at <= known_at)
        if source is not None:
            stmt = stmt.where(PriceBar.source == _source_name(source))
        bars = session.scalars(stmt.order_by(PriceBar.as_of_date, PriceBar.fetched_at)).all()
        rows = [
            dict(
                time=b.as_of_date,
                open=float(b.open),
                high=float(b.high),
                low=float(b.low),
                close=float(b.close),
                volume=b.volume,
                id=b.id,
                source=b.source,
                source_url=b.source_url,
                price_unit=b.price_unit,
                adjustment_verified=b.adjustment_verified,
                fetched_at=b.fetched_at,
                available_at=b.available_at,
                as_of_date=b.as_of_date,
                payload_sha256=b.payload_sha256,
            )
            for b in bars
        ]
        return (
            pd.DataFrame(rows).drop_duplicates("time", keep="last").sort_values("time")
            if rows
            else pd.DataFrame()
        )


def get_market_calendar(start, end, known_at=None, source=None):
    """Sessions on which any stored stock traded (the market calendar for gap checks)."""
    with Session(engine) as session:
        stmt = select(PriceBar.as_of_date).where(
            PriceBar.as_of_date >= start, PriceBar.as_of_date <= end
        )
        if known_at is not None:
            stmt = stmt.where(PriceBar.available_at <= known_at)
        if source is not None:
            stmt = stmt.where(PriceBar.source == _source_name(source))
        return sorted(set(session.scalars(stmt.distinct()).all()))


def get_fundamentals(symbol, known_at=None, source=None):
    with Session(engine) as session:
        stmt = select(FundamentalValue).where(FundamentalValue.symbol == symbol)
        if known_at is not None:
            stmt = stmt.where(
                FundamentalValue.available_at <= known_at,
                FundamentalValue.period_end <= known_at.date(),
            )
        if source is not None:
            stmt = stmt.where(FundamentalValue.source == _source_name(source))
        vals = session.scalars(
            stmt.order_by(FundamentalValue.period_end, FundamentalValue.fetched_at)
        ).all()
        rows = [
            dict(
                id=v.id,
                period_end=v.period_end,
                period_type=v.period_type,
                metric=v.metric,
                value=float(v.value) if v.value is not None else None,
                source=v.source,
                source_url=v.source_url,
                available_at=v.available_at,
                publication_inferred=v.publication_inferred,
                vintage_verified=v.vintage_verified,
                published_at=v.published_at,
                fetched_at=v.fetched_at,
                as_of_date=v.as_of_date,
                unit=v.unit,
                original_unit=v.original_unit,
                revision=v.revision,
                payload_sha256=v.payload_sha256,
                missing_reason=v.missing_reason,
            )
            for v in vals
        ]
        return (
            pd.DataFrame(rows).drop_duplicates(["period_end", "period_type", "metric"], keep="last")
            if rows
            else pd.DataFrame()
        )


def get_news(symbols, days, known_at=None, source=None):
    cutoff = known_at or datetime.now(UTC)
    with Session(engine) as session:
        items = session.scalars(
            select(NewsItem).where(
                NewsItem.available_at <= cutoff,
                NewsItem.published_at <= cutoff,
                NewsItem.published_at >= cutoff - timedelta(days=days),
            )
        ).all()
        associations = session.scalars(
            select(SourceFetch).where(
                SourceFetch.kind == "news_symbol",
                SourceFetch.symbol.in_(symbols),
                SourceFetch.fetched_at <= cutoff,
            )
        ).all()
        eligible = {}
        for association in sorted(associations, key=lambda a: a.fetched_at):
            if source is None or association.source == _source_name(source):
                eligible[association.unit_metadata.get("news_id")] = association
        all_associated = set(
            session.scalars(
                select(SourceFetch.payload_sha256).where(SourceFetch.kind == "news_symbol")
            ).all()
        )
        return pd.DataFrame(
            [
                dict(
                    id=n.id,
                    title=n.title,
                    url=n.url,
                    published_at=n.published_at,
                    source=eligible[n.id].source if n.id in eligible else n.source,
                    source_url=eligible[n.id].source_url if n.id in eligible else n.source_url,
                    fetched_at=eligible[n.id].fetched_at if n.id in eligible else n.fetched_at,
                    available_at=max(n.published_at, eligible[n.id].fetched_at)
                    if n.id in eligible
                    else n.available_at,
                    as_of_date=n.as_of_date,
                    payload_sha256=n.payload_sha256,
                    timestamp_verified=n.timestamp_verified,
                )
                for n in items
                if n.id in eligible
                or (
                    n.dedup_hash not in all_associated
                    and len(n.symbols) == 1
                    and n.symbols[0] in symbols
                    and (source is None or n.source == _source_name(source))
                )
            ]
        )


def record_data_quality_issue(issue):
    with Session(engine) as session:
        session.add(issue)
        session.commit()


def save_universe_snapshot(batch):
    raise ValueError("Current membership cannot be persisted as a verified historical snapshot")
