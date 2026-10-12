"""Cross-record data quality checks run after each refresh (stage 1 validation).

Pure functions take DataFrames so they are unit-testable; ``run_checks`` loads the
latest stored vintage for one symbol and returns DataQualityIssue rows.
"""

from __future__ import annotations

import unicodedata
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.data.validator import _issue
from backend.app.db.models import FundamentalValue, PriceBar

ASSETS = {"tổng cộng tài sản", "tổng tài sản"}
LIABILITIES = {"nợ phải trả", "tổng nợ phải trả"}
EQUITY = {"vốn chủ sở hữu"}


def _norm(label: str) -> str:
    return unicodedata.normalize("NFC", label.split(":", 1)[-1]).strip().casefold()


def price_unit_multiplier(
    close_at_period_end: float, market_cap_vnd: float, shares: float
) -> float | None:
    """Infer the price scale from market cap / shares (VND per share) vs the stored close.

    The check only separates VND from thousand VND (a 1000x gap), so it accepts a
    factor-of-2 band. VCI values market cap on a date other than the quarter end, and
    the close is back-adjusted, so 10-37% gaps are normal (2026-Q2: ACB 1.12, LPB 1.31).
    Returns 1 or 1000, or None when neither scale fits.
    """
    if not close_at_period_end or not shares or not market_cap_vnd:
        return None
    implied = market_cap_vnd / shares
    for multiplier in (1, 1000):
        if 0.5 <= close_at_period_end * multiplier / implied <= 2.0:
            return multiplier
    return None


def market_cap_price_gap(
    closes: list[tuple[date, float]],
    market_cap_vnd: float,
    shares: float,
    multiplier: float,
    fetched_on: date,
) -> tuple[date, float] | None:
    """Smallest relative gap between VCI's market cap / shares and a close VCI could have used.

    Checked 2026-10-10 on all 30 VN30 stocks: VCI values the newest quarter's market cap at
    the latest close before the fetch (24/30 exact, the rest within 1.1%), not at quarter
    end. Candidates are the last two sessions on/before ``fetched_on`` so a fetch made
    before that day's close still matches. Returns (session, gap) or None.
    """
    if not closes or not shares or not market_cap_vnd:
        return None
    implied = market_cap_vnd / shares
    candidates = sorted((d, c) for d, c in closes if d <= fetched_on)[-2:]
    gaps = [(d, abs(c * multiplier / implied - 1)) for d, c in candidates if c]
    return min(gaps, key=lambda item: item[1]) if gaps else None


def missing_sessions(own_dates: list[date], calendar: list[date]) -> list[date]:
    """Market sessions (dates any VN30 stock traded) absent between a stock's first/last bar."""
    if not own_dates:
        return []
    first, last, own = min(own_dates), max(own_dates), set(own_dates)
    return [d for d in calendar if first <= d <= last and d not in own]


def balance_gap(rows: dict[str, float]) -> float | None:
    """Relative gap |assets - (liabilities + equity)| / assets, or None if not checkable."""
    pick = {
        name: next((v for k, v in rows.items() if _norm(k) in labels and v is not None), None)
        for name, labels in (("a", ASSETS), ("l", LIABILITIES), ("e", EQUITY))
    }
    if None in pick.values() or not pick["a"]:
        return None
    return abs(pick["a"] - pick["l"] - pick["e"]) / abs(pick["a"])


def revisions(older: pd.DataFrame, newer: pd.DataFrame, tolerance: float = 1e-6) -> pd.DataFrame:
    """Metric/period values that changed between two vintages (retroactive restatement)."""
    key = ["metric", "period_end", "period_type"]
    merged = older[key + ["value"]].merge(newer[key + ["value"]], on=key, suffixes=("_old", "_new"))
    merged = merged.dropna(subset=["value_old", "value_new"])
    scale = merged[["value_old", "value_new"]].abs().max(axis=1).clip(lower=1)
    changed = (merged.value_old - merged.value_new).abs() / scale > tolerance
    return merged.loc[changed]


def run_checks(engine, symbol: str, source: str, settings) -> tuple[list, dict]:
    """Return (issues, facts) for one symbol from the stored data."""
    tolerance = settings.data_requirements["quality"]["balance_relative_tolerance"]
    issues, facts = [], {}
    with Session(engine) as session:
        bars = pd.DataFrame(
            session.execute(
                select(
                    PriceBar.symbol, PriceBar.as_of_date, PriceBar.close, PriceBar.fetched_at
                ).where(PriceBar.source == source)
            ).all(),
            columns=["symbol", "as_of_date", "close", "fetched_at"],
        )
        # An intraday bar is re-fetched after the close: keep the newest vintage per session,
        # as get_prices does (FPT 2026-10-09: 58.3 at 11:15 vs closing 57.9).
        bars = bars.sort_values("fetched_at").drop_duplicates(["symbol", "as_of_date"], keep="last")
        values = pd.DataFrame(
            session.execute(
                select(
                    FundamentalValue.metric,
                    FundamentalValue.period_end,
                    FundamentalValue.period_type,
                    FundamentalValue.value,
                    FundamentalValue.revision,
                    FundamentalValue.fetched_at,
                ).where(FundamentalValue.symbol == symbol, FundamentalValue.source == source)
            ).all(),
            columns=["metric", "period_end", "period_type", "value", "revision", "fetched_at"],
        )
    if not values.empty:
        values["value"] = values["value"].map(lambda v: float(v) if v is not None else None)
    today = date.today()

    own = bars.loc[bars.symbol == symbol]
    if not own.empty:
        gaps = missing_sessions(list(own.as_of_date), sorted(bars.as_of_date.unique()))
        facts["missing_sessions"] = len(gaps)
        if gaps:
            issues.append(
                _issue(
                    symbol,
                    gaps[-1],
                    "PRICE_SESSION_MISSING",
                    f"{len(gaps)} phiên thị trường không có giá (gần nhất {gaps[-1]}); "
                    "có thể do tạm ngừng giao dịch hoặc nguồn thiếu",
                )
            )

    if values.empty:
        return issues, facts
    latest = values.sort_values("fetched_at").drop_duplicates(
        ["metric", "period_end", "period_type"], keep="last"
    )

    # Price unit: market cap / shares at the latest quarter vs close on/before quarter end.
    ratio_q = latest.loc[latest.period_type.eq("quarter")]
    cap = ratio_q.loc[ratio_q.metric.eq("ratio:Market Cap")].set_index("period_end").value
    shares = (
        ratio_q.loc[ratio_q.metric.eq("ratio:Outstanding Shares (mil)")]
        .set_index("period_end")
        .value
    )
    for period in sorted(set(cap.dropna().index) & set(shares.dropna().index), reverse=True)[:1]:
        closes = own.loc[own.as_of_date <= period].sort_values("as_of_date")
        if closes.empty:
            continue
        close = float(closes.close.iloc[-1])
        multiplier = price_unit_multiplier(close, float(cap[period]), float(shares[period]))
        facts["price_unit_multiplier"] = multiplier
        if multiplier:
            implied = float(cap[period]) / float(shares[period])
            facts["price_to_market_cap_ratio"] = round(close * multiplier / implied, 3)
        if multiplier is None:
            issues.append(
                _issue(
                    symbol,
                    period,
                    "PRICE_UNIT_UNVERIFIED",
                    f"Giá đóng cửa kỳ {period} lệch quá 2 lần so với vốn hóa/số cổ phiếu ở cả "
                    "đơn vị đồng và nghìn đồng: không xác định được đơn vị giá",
                    "HIGH",
                )
            )
            continue
        # (b) Consistency: the close on VCI's valuation session must match within a tight band.
        fetched = ratio_q.loc[
            ratio_q.metric.eq("ratio:Market Cap") & ratio_q.period_end.eq(period), "fetched_at"
        ].max()
        stamp = pd.Timestamp(fetched)  # stored as naive UTC
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp
        fetched_on = stamp.tz_convert("Asia/Ho_Chi_Minh").date()
        match = market_cap_price_gap(
            list(zip(own.as_of_date, own.close.astype(float), strict=True)),
            float(cap[period]),
            float(shares[period]),
            multiplier,
            fetched_on,
        )
        tolerance_cap = settings.data_requirements["quality"].get(
            "market_cap_price_tolerance", 0.02
        )
        if match is not None:
            facts["market_cap_session"], facts["market_cap_price_gap"] = (
                match[0].isoformat(),
                round(match[1], 4),
            )
        if match is None or match[1] > tolerance_cap:
            issues.append(
                _issue(
                    symbol,
                    period,
                    "PRICE_MARKET_CAP_MISMATCH",
                    "Giá đóng cửa phiên định giá vốn hóa của nguồn "
                    + (f"({match[0]}) lệch {match[1]:.2%}" if match else "không có")
                    + f" so với vốn hóa/số cổ phiếu (ngưỡng {tolerance_cap:.0%}): chuỗi giá có "
                    "thể chưa điều chỉnh cổ tức/chia tách hoặc số cổ phiếu đã đổi",
                    "HIGH",
                )
            )

    # Accounting identity on every quarter of the latest vintage.
    balance = latest.loc[latest.metric.str.startswith("balance:")]
    worst = None
    for (period_end, period_type), group in balance.groupby(["period_end", "period_type"]):
        gap = balance_gap(dict(zip(group.metric, group.value, strict=True)))
        if gap is not None and (worst is None or gap > worst[0]):
            worst = (gap, period_end, period_type)
    facts["balance_max_gap"] = worst[0] if worst else None
    if worst is None:
        issues.append(
            _issue(symbol, today, "FA_BALANCE_UNCHECKABLE", "Không đủ dòng tổng tài sản/nợ/vốn")
        )
    elif worst[0] > tolerance:
        issues.append(
            _issue(
                symbol,
                worst[1],
                "FA_BALANCE_MISMATCH",
                f"Tổng tài sản ≠ nợ + vốn chủ ({worst[0]:.2%}) kỳ {worst[1]} ({worst[2]})",
                "HIGH",
            )
        )

    # Retroactive restatement: each fetch is one statement x period type, so compare the two
    # newest vintages within the same statement and period type. Vintages from before the
    # 2018 period-selection fix are not comparable and are skipped.
    from backend.app.data.store import VALID_FINANCIAL_VINTAGES
    from backend.app.db.models import SourceFetch

    with Session(engine) as session:
        valid = set(
            session.scalars(
                select(SourceFetch.payload_sha256).where(
                    SourceFetch.symbol == symbol,
                    SourceFetch.schema_version.in_(VALID_FINANCIAL_VINTAGES),
                )
            ).all()
        )
    comparable = values.loc[values.revision.isin(valid)].copy()
    comparable["statement"] = comparable.metric.str.split(":", n=1).str[0]
    changed_parts = []
    for _, part in comparable.groupby(["statement", "period_type"]):
        vintages = (
            part.groupby("revision").fetched_at.max().sort_values(ascending=False).index.tolist()
        )
        if len(vintages) >= 2:
            changed_parts.append(
                revisions(
                    part.loc[part.revision.eq(vintages[1])],
                    part.loc[part.revision.eq(vintages[0])],
                )
            )
    if changed_parts:
        changed = pd.concat(changed_parts)
        facts["restated_values"] = len(changed)
        if len(changed):
            sample = changed.iloc[0]
            issues.append(
                _issue(
                    symbol,
                    sample.period_end,
                    "FA_RESTATEMENT_DETECTED",
                    f"{len(changed)} giá trị BCTC đổi so với lần tải trước "
                    f"(ví dụ {sample.metric} kỳ {sample.period_end}); bản cũ vẫn được giữ",
                )
            )
    return issues, facts
