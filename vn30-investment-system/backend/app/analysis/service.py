"""Point-in-time cached analysis. No network or fabricated fallback values."""

import hashlib
import json
from bisect import bisect_right
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from backend.app.analysis.fa import FAResult, compute_fa_inputs, score_fa_group
from backend.app.analysis.scoring import (
    DISCLAIMER,
    compute_composite_score,
    rank_stocks,
    score_news_component,
    weight_sensitivity,
)
from backend.app.analysis.ta import TAResult, compute_ma, compute_macd, compute_rsi, score_ta
from backend.app.core import clock
from backend.app.data.store import (
    _source_name,
    get_fundamentals,
    get_market_calendar,
    get_news,
    get_prices,
    latest_news_check,
)

ALIASES = {
    "Net Sales": "Doanh thu thuần",
    "Revenue (Bn. VND)": "Doanh thu thuần",
    "Net Profit For the Year": "Lợi nhuận sau thuế",
    "Net Profit For the Year (Bn. VND)": "Lợi nhuận sau thuế",
    "Cost of Sales": "Giá vốn",
    "Inventories": "Hàng tồn kho",
    "Owners' Equity": "equity",
    "Total Equity": "equity",
}

# VCI SDK changed metric labels between versions. Map old (English short) names
# to their modern (Vietnamese long) equivalents so _statements() can merge them
# into a single row with the most-recent periods kept.  Keys are casefold()ed.
_RATIO_EQUIVALENCES: dict[str, str] = {
    "roe (%)": "Tỷ suất lợi nhuận trên vốn chủ sở hữu bình quân (ROEA)",
    "roa (%)": "Tỷ suất sinh lợi trên tổng tài sản bình quân (ROAA)",
    "p/e": "Chỉ số giá thị trường trên thu nhập (P/E)",
    "p/b": "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
    "p/s": "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
    "price to earnings": "Chỉ số giá thị trường trên thu nhập (P/E)",
    "p/e (x)": "Chỉ số giá thị trường trên thu nhập (P/E)",
    "gross margin (%)": "Tỷ suất lợi nhuận gộp biên",
    "after-tax profit margin (%)": "Tỷ suất sinh lợi trên doanh thu thuần",
    "ebit margin (%)": "Tỷ lệ lãi EBIT",
    "net interest margin": "Net Interest Margin",  # kept as-is when VN name unavailable
    "npl (%)": "NPL (%)",
    "cir": "CIR",
    "casa ratio": "CASA (%)",
    "loan loss reserves/npls": "Tỷ lệ bao phủ nợ xấu",
    "cost/income ratio": "CIR",
    "dividend yield (%)": "Tỷ suất cổ tức",
    "debt to equity": "Tỷ số Nợ trên Vốn chủ sở hữu",
    "debt/equity": "Tỷ số Nợ vay trên Vốn chủ sở hữu",
    "current ratio": "Tỷ số thanh toán hiện hành (ngắn hạn)",
    "quick ratio": "Tỷ số thanh toán nhanh",
    "cash ratio": "Tỷ số thanh toán bằng tiền mặt",
    "asset turnover": "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
    "fixed asset turnover": "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
    "roic": "ROIC",
}


def _canonical_name(raw_name: str) -> str:
    """Return the canonical (newest SDK) label for a ratio metric name.

    If the raw name (case-insensitively) matches a known old→new mapping,
    return the new name.  Otherwise return the original name unchanged.
    """
    folded = raw_name.strip().casefold()
    return _RATIO_EQUIVALENCES.get(folded, raw_name)


KINDS = ("income", "balance", "cashflow", "ratio")
UNVERIFIED = "SOURCE_NATIVE_UNVERIFIED"


def _statements(frame):
    """Merge equivalent labels without mixing units or reviving withdrawn values.

    Per (statement, canonical label, period): keep the newest knowledge (max available_at,
    then max fetched_at, explicit NULL revisions included); the value survives only if
    every kept row agrees on unit and value. A period whose unit differs from the newest
    period's unit is blanked. Vectorized (was 13 s/stock as nested groupby loops).
    """
    if not frame.empty and "source" in frame and frame.source.dropna().nunique() > 1:
        raise ValueError("Financial statements must use one selected source")
    if frame.empty:
        return {kind: pd.DataFrame() for kind in KINDS}
    data = frame.copy()
    parts = data.metric.str.split(":", n=1)
    data["kind"], data["name"] = parts.str[0], parts.str[1]
    data = data.loc[data.kind.isin(KINDS)]
    data["canonical"] = data.name.map(lambda name: ALIASES.get(name, name))
    is_ratio = data.kind.eq("ratio")
    data.loc[is_ratio, "canonical"] = data.loc[is_ratio, "canonical"].map(_canonical_name)
    data["unit"] = data["unit"].fillna(UNVERIFIED) if "unit" in data else UNVERIFIED
    keys = ["kind", "canonical", "period_end", "period_type"]
    for timestamp in ("available_at", "fetched_at"):
        if timestamp in data:
            newest = data.groupby(keys, dropna=False)[timestamp].transform("max")
            data = data.loc[newest.isna() | data[timestamp].eq(newest)]
    grouped = data.groupby(keys, dropna=False)
    cells = pd.DataFrame(
        {
            "units": grouped.unit.nunique(),
            "unit": grouped.unit.first(),
            "values": grouped.value.nunique(dropna=False),
            "value": grouped.value.first(),
        }
    ).reset_index()
    agreed = cells.units.eq(1)
    cells["unit"] = cells.unit.where(agreed, UNVERIFIED)
    cells["value"] = cells.value.where(agreed & cells["values"].eq(1)).astype(float)
    ends = pd.to_datetime(cells.period_end)
    cells["label"] = ends.dt.year.astype(str).where(
        cells.period_type.ne("quarter"),
        ends.dt.year.astype(str) + "-Q" + ((ends.dt.month - 1) // 3 + 1).astype(str),
    )
    # Newest period decides the row unit (quarter before year on the same end date).
    latest = (
        cells.sort_values(["period_end", "period_type"], ascending=[False, True])
        .drop_duplicates(["kind", "canonical"])
        .set_index(["kind", "canonical"])
        .unit
    )
    cells["row_unit"] = [latest[(k, c)] for k, c in zip(cells.kind, cells.canonical, strict=True)]
    cells["value"] = cells.value.where(cells.unit.eq(cells.row_unit))
    output = {}
    for kind in KINDS:
        part = cells.loc[cells.kind.eq(kind)]
        if part.empty:
            output[kind] = pd.DataFrame()
            continue
        table = part.pivot_table(
            index="canonical", columns="label", values="value", aggfunc="first", dropna=False
        )
        table = table.reindex(columns=sorted(part.label.unique()))
        table.columns.name = None
        table.insert(0, "unit", [latest[(kind, name)] for name in table.index])
        table.insert(0, "item_en", table.index)
        table.insert(0, "item", table.index)
        output[kind] = table.reset_index(drop=True)
    return output


def _recent_periods(fundamentals: pd.DataFrame, quarters: int, years: int = 5) -> pd.DataFrame:
    """Keep only the newest periods for display; provenance IDs still list every input."""
    if fundamentals.empty:
        return fundamentals
    keep = set()
    for period_type, count in (("quarter", quarters), ("year", years)):
        ends = fundamentals.loc[fundamentals.period_type.eq(period_type), "period_end"]
        keep.update(sorted(ends.dropna().unique(), reverse=True)[:count])
    shown = fundamentals.loc[fundamentals.period_end.isin(keep)]
    return shown.loc[shown.value.notna()]


def _clean(records):
    import json

    return (
        json.loads(pd.DataFrame(records).to_json(orient="records", date_format="iso"))
        if records
        else []
    )


def _price_lookup(prices: pd.DataFrame, multiplier: float):
    """price_at(day) -> close in VND of the last session on/before ``day`` (or None)."""
    if prices.empty:
        return lambda day: None
    days = [pd.Timestamp(d).date() for d in prices.time]
    closes = [float(c) * multiplier for c in prices.close]

    def price_at(day):
        index = bisect_right(days, day)
        return closes[index - 1] if index else None

    return price_at


def _before_margin_cap(composite, fa, fa_weight: float) -> dict:
    """FA and S as they would be without the margin peak cap (shown next to the capped)."""
    summary = (fa.breakdown or {}).get("_summary", {})
    fa_before = summary.get("score_before_margin_cap")
    total = composite.total_score
    return {
        "fa_score_before_margin_cap": fa_before,
        "total_score_before_margin_cap": (
            round(total + fa_weight * (fa_before - fa.score), 4)
            if None not in (total, fa_before, fa.score)
            else None
        ),
    }


def _with_uncapped(rows: list[dict], before: dict) -> list[dict]:
    """Add S and rank without the margin peak cap, so both orders are always shown."""
    for row in rows:
        row["total_score_before_margin_cap"] = before.get(row["symbol"])
    ranked = sorted(
        (r for r in rows if r["total_score_before_margin_cap"] is not None),
        key=lambda r: (-r["total_score_before_margin_cap"], r["symbol"]),
    )
    order = {r["symbol"]: i for i, r in enumerate(ranked, start=1)}
    for row in rows:
        row["rank_before_margin_cap"] = order.get(row["symbol"])
    return rows


def canonical_hash(payload) -> str:
    """sha256 of canonical JSON (sorted keys, floats rounded to 1e-6)."""

    def normalize(value):
        if isinstance(value, float):
            return round(value, 6)
        if isinstance(value, dict):
            return {str(k): normalize(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [normalize(v) for v in value]
        if isinstance(value, date | datetime):
            return value.isoformat()
        return value

    text = json.dumps(normalize(payload), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _data_rows(prices, fundamentals, news, check) -> list:
    rows = []
    for name, frame in (("price", prices), ("fundamental", fundamentals), ("news", news)):
        if not frame.empty:
            rows += sorted(
                [name, int(i), str(h)] for i, h in zip(frame.id, frame.payload_sha256, strict=True)
            )
    if check is not None:
        rows.append(["news_check", int(check.id), str(check.payload_sha256)])
    return rows


def cutoff_for(as_of: date, settings) -> tuple[datetime, date]:
    """(known_at, last complete price session date) for an analysis day.

    Everything stored after 23:59 VN time of ``as_of`` is unknown. On the current day the
    cutoff is "now", and before the 16:00 close the session is not complete yet.
    """
    vietnam = ZoneInfo("Asia/Ho_Chi_Minh")
    cutoff = datetime.combine(as_of, time.max, vietnam).astimezone(UTC)
    price_as_of = as_of
    now_local = clock.now_vn()
    if as_of == now_local.date():
        cutoff = min(cutoff, clock.now_utc())
        close_time = time.fromisoformat(settings.sources["price_complete_after_local"])
        if now_local.time() < close_time:
            price_as_of -= timedelta(days=1)
    return cutoff, price_as_of


def price_series(
    symbol: str, start: date, end: date, settings, known_at: datetime | None = None
) -> dict:
    """Stored VCI bars (newest vintage per session) with MA/RSI/MACD for charts.

    Indicators are computed on the returned window only, so the first ``window`` values are
    null by construction rather than filled.
    """
    source = settings.sources["provider_source"]
    prices = get_prices(symbol, start, end, known_at=known_at, source=source)
    columns = ["time", "open", "high", "low", "close", "volume", "fetched_at", "available_at"]
    chart = prices[columns].copy() if not prices.empty else pd.DataFrame(columns=columns)
    if not chart.empty:
        for window in settings.scoring["ta"]["ma_windows"]:
            chart[f"ma{window}"] = compute_ma(chart.close, window)
        chart["rsi14"] = compute_rsi(chart.close, settings.scoring["ta"]["rsi_window"])
        chart["macd"], chart["macd_signal"], chart["macd_histogram"] = compute_macd(chart.close)
    return {
        "symbol": symbol,
        "source": _source_name(source),
        "price_unit": "nghìn VND (giá điều chỉnh của nguồn)",
        "volume_unit": "cổ phiếu",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "known_at": known_at.isoformat() if known_at else None,
        "bars": _clean(chart.to_dict("records")),
    }


def analyze_cached(
    symbols: list[dict],
    as_of: date,
    settings,
    report_symbols: set[str] | None = None,
    progress=None,
) -> dict:
    """Score the selection at ``as_of`` from stored data known by the 16:00 cutoff.

    FA is scored per sector group (percentile for banking, absolute + own history for
    smaller groups), TA on each stock's own sessions with the market calendar for gap
    checks, NEWS with NO_NEWS distinct from a missing/failed source. data_hash covers every
    input row (id + payload hash), result_hash the full scored output: same config + same
    data gives the same hashes.

    ``symbols`` are the FA peer universe (normally the whole VN30 basket); only
    ``report_symbols`` (default: all) are ranked and returned, so a user selecting three
    banks still sees them scored against all VN30 banks. ``progress(done, total, stage)``
    is called after each symbol is loaded and scored.
    """
    context = load_inputs(symbols, as_of, settings, report_symbols, progress)
    return score_inputs(context, settings, progress)


def load_inputs(
    symbols: list[dict],
    as_of: date,
    settings,
    report_symbols: set[str] | None = None,
    progress=None,
) -> dict:
    """Read every input known at the cutoff and value the FA indicators (the slow part).

    The returned context can be re-scored with :func:`score_inputs` under settings that
    differ only in scoring thresholds/weights (sensitivity analysis); anything that changes
    which indicators are valued, or their plausible ranges, needs a new load.
    """
    from time import perf_counter

    timing: dict[str, float] = {}
    started = perf_counter()
    cutoff, price_as_of = cutoff_for(as_of, settings)
    report = set(report_symbols) if report_symbols else {s["symbol"] for s in symbols}
    source = settings.sources["provider_source"]
    requirements = settings.data_requirements
    multiplier = float(settings.sector_metrics["method"]["price_unit_multiplier"])
    history_days = int(settings.sector_metrics["method"]["own_history_max_quarters"]) * 92 + 400
    calendar = get_market_calendar(
        price_as_of - timedelta(days=500), price_as_of, known_at=cutoff, source=source
    )
    total = 2 * len(symbols)
    loaded, inputs, sectors, data_rows = {}, {}, {}, []
    for index, item in enumerate(symbols, start=1):
        symbol, sector = item["symbol"], item["sector"]
        prices = get_prices(
            symbol,
            as_of - timedelta(days=history_days),
            price_as_of,
            known_at=cutoff,
            source=source,
        )
        fundamentals = get_fundamentals(symbol, known_at=cutoff, source=source)
        news = get_news([symbol], requirements["news_window_days"], known_at=cutoff, source=source)
        check = latest_news_check(symbol, known_at=cutoff, source=source)
        statements = _statements(fundamentals)
        price_at = _price_lookup(prices, multiplier)
        inputs[symbol] = compute_fa_inputs(
            statements, sector, settings.sector_metrics, requirements, as_of, price_at
        )
        sectors[symbol] = sector
        loaded[symbol] = (prices, fundamentals, news, check)
        if symbol in report:
            data_rows.append([symbol, _data_rows(prices, fundamentals, news, check)])
        if progress:
            progress(index, total, "load_and_fa_inputs")
    timing["load_and_fa_inputs"] = perf_counter() - started
    return {
        "symbols": symbols,
        "as_of": as_of,
        "cutoff": cutoff,
        "calendar": calendar,
        "report": report,
        "loaded": loaded,
        "inputs": inputs,
        "sectors": sectors,
        "data_rows": data_rows,
        "timing": timing,
    }


def score_inputs(context: dict, settings, progress=None) -> dict:
    """FA group scores, TA, NEWS, composite, ranking and hashes from a loaded context."""
    from time import perf_counter

    symbols, as_of, cutoff = context["symbols"], context["as_of"], context["cutoff"]
    calendar, report, loaded = context["calendar"], context["report"], context["loaded"]
    inputs, sectors, data_rows = context["inputs"], context["sectors"], context["data_rows"]
    timing = dict(context["timing"])
    source = settings.sources["provider_source"]
    requirements = settings.data_requirements
    multiplier = float(settings.sector_metrics["method"]["price_unit_multiplier"])
    total = 2 * len(symbols)
    mark = perf_counter()
    fa_results = score_fa_group(
        inputs, sectors, settings.sector_metrics, as_of, "vnstock/" + source.upper()
    )
    timing["fa_group_scoring"] = perf_counter() - mark
    mark = perf_counter()

    scores, stocks = [], []
    for index, item in enumerate(symbols, start=len(symbols) + 1):
        symbol, sector = item["symbol"], item["sector"]
        if progress:
            progress(index, total, "ta_news_composite")
        if symbol not in report:
            continue
        prices, fundamentals, news, check = loaded[symbol]
        fa = fa_results[symbol]
        quarters = (
            fundamentals.loc[fundamentals.period_type.eq("quarter"), "period_end"]
            if not fundamentals.empty
            else pd.Series(dtype=object)
        )
        latest_quarter = quarters.max() if len(quarters) else None
        if len(quarters.unique()) < requirements["min_quarters"]:
            fa = FAResult(None, "INSUFFICIENT_DATA", ["Không đủ số quý BCTC"], fa.breakdown)
        elif (as_of - latest_quarter).days > requirements["fundamental_stale_days"] + requirements[
            "quarter_publication_lag_days"
        ]:
            fa = FAResult(None, "INSUFFICIENT_DATA", ["BCTC đã cũ"], fa.breakdown)
        ta = score_ta(
            prices,
            settings.scoring,
            calendar=calendar,
            min_traded_value_vnd=requirements.get("min_average_daily_value_vnd"),
            price_unit_multiplier=multiplier,
        )
        if not prices.empty and (as_of - pd.Timestamp(prices.time.max()).date()).days > (
            requirements.get("price_stale_calendar_days", 7)
        ):
            ta = TAResult(None, "INSUFFICIENT_DATA", ["Chuỗi giá đã cũ"], ta.breakdown)
        ns = score_news_component(news, check, settings.scoring, cutoff)
        composite = compute_composite_score(symbol, sector, fa, ta, ns, settings.scoring["weights"])
        scores.append(composite)
        stocks.append(
            {
                "symbol": symbol,
                "sector": sector,
                "status": composite.status,
                "total_score": composite.total_score,
                **_before_margin_cap(composite, fa, settings.scoring["weights"]["FA"]),
                "fa_score": fa.score,
                "ta_score": ta.score,
                "news_score": ns.score,
                "data_completeness": composite.data_completeness,
                "flags": composite.flags,
                "reasons": composite.reasons,
                "breakdown": composite.breakdown,
                "fundamentals": _clean(
                    _recent_periods(
                        fundamentals, requirements["valuation_history_quarters"]
                    ).to_dict("records")
                ),
                "news": _clean(news.to_dict("records")),
                "last_price": (
                    {
                        "session": str(prices.time.iloc[-1]),
                        "close": float(prices.close.iloc[-1]),
                        "unit": "nghìn VND",
                    }
                    if not prices.empty
                    else None
                ),
                "provenance": {
                    "price_ids": prices.id.tolist() if not prices.empty else [],
                    "fundamental_ids": fundamentals.id.tolist() if not fundamentals.empty else [],
                    "news_ids": news.id.tolist() if not news.empty else [],
                    "news_check_id": check.id if check is not None else None,
                    "known_at": cutoff.isoformat(),
                    "source": "vnstock/" + source.upper(),
                    "price_sessions": (
                        [str(prices.time.min()), str(prices.time.max())]
                        if not prices.empty
                        else None
                    ),
                    "adjustments_verified": bool(
                        not prices.empty and prices.adjustment_verified.all()
                    ),
                    "financial_publications_inferred": bool(
                        fundamentals.empty or fundamentals.publication_inferred.any()
                    ),
                    "financial_vintages_verified": bool(
                        not fundamentals.empty and fundamentals.vintage_verified.all()
                    ),
                },
            }
        )
    timing["ta_news_composite"] = perf_counter() - mark
    mark = perf_counter()
    main, secondary = rank_stocks(scores, settings.scoring.get("percentile_tiers"))
    sensitivity = (
        weight_sensitivity(scores, settings.scoring.get("sensitivity_weights", {}), "base_45_35_20")
        if settings.scoring.get("sensitivity_weights")
        else {}
    )
    data_hash = canonical_hash(data_rows)
    before = {s["symbol"]: s["total_score_before_margin_cap"] for s in stocks}
    scored = {
        "main_ranking": _with_uncapped([asdict(r) for r in main], before),
        "secondary_ranking": _with_uncapped([asdict(r) for r in secondary], before),
        "breakdowns": {s["symbol"]: s["breakdown"] for s in stocks},
    }
    timing["ranking_and_hashes"] = perf_counter() - mark
    return {
        "as_of_date": as_of.isoformat(),
        "known_at": cutoff.isoformat(),
        "config_hash": settings.config_hash,
        "config_versions": {
            "scoring": settings.scoring["version"],
            "sector_metrics": settings.sector_metrics["version"],
            "data_requirements": requirements["version"],
        },
        "peer_universe": sorted(s["symbol"] for s in symbols),
        "data_hash": data_hash,
        "result_hash": canonical_hash(scored),
        "main_ranking": scored["main_ranking"],
        "secondary_ranking": scored["secondary_ranking"],
        "sensitivity": sensitivity,
        "stocks": stocks,
        "timing": {k: round(v, 4) for k, v in timing.items()},
        "disclaimer": DISCLAIMER,
    }
