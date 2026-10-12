"""Technical Analysis scoring engine with explicit normalization rules."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from backend.app.core.config import MetricRule

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TAResult:
    """TA score with full breakdown for transparency."""

    score: float | None
    status: str  # COMPLETE, PARTIAL_ANALYSIS, INSUFFICIENT_DATA
    reasons: list[str]
    breakdown: dict[str, Any]


def compute_ma(series: pd.Series, window: int) -> pd.Series:
    """Simple moving average."""
    return series.rolling(window=window, min_periods=window).mean()


def compute_rsi(series: pd.Series, window: int = 14) -> pd.Series:
    """Relative Strength Index using exponential moving average of gains/losses."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_gain = gain.ewm(com=window - 1, min_periods=window).mean()
    avg_loss = loss.ewm(com=window - 1, min_periods=window).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    result = 100.0 - (100.0 / (1.0 + rs))
    result = result.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
    return result.mask((avg_loss == 0) & (avg_gain == 0), 50.0)


def compute_macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """MACD line, signal line, and histogram."""
    ema_fast = series.ewm(span=fast, min_periods=fast).mean()
    ema_slow = series.ewm(span=slow, min_periods=slow).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, min_periods=signal).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def compute_atr(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    window: int = 14,
    method: str = "wilder",
) -> pd.Series:
    """Average True Range.

    ``wilder`` (Wilder 1978, as TA-Lib): seed with the mean of the first ``window`` true
    ranges, then ATR_t = (ATR_{t-1}·(n−1) + TR_t) / n. ``sma``: rolling mean of TR. The
    first bar has no previous close, so its true range is undefined under both methods.
    """
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1).where(prev_close.notna())
    if method == "sma":
        return true_range.rolling(window=window, min_periods=window).mean()
    if method != "wilder":
        raise ValueError(f"Unknown ATR method: {method}")
    values = true_range.to_numpy(dtype=float)
    atr = np.full(len(values), np.nan)
    if len(values) > window:
        atr[window] = values[1 : window + 1].mean()
        for i in range(window + 1, len(values)):
            atr[i] = (atr[i - 1] * (window - 1) + values[i]) / window
    return pd.Series(atr, index=close.index)


def normalize_metric(value: float, rule: MetricRule) -> float:
    """Clipped linear normalization to 0-100 scale.

    Args:
        value: Raw metric value.
        rule: Normalization rule with lower/upper bounds and direction.

    Returns:
        Score between 0 and 100.
    """
    if not np.isfinite(value):
        return np.nan

    # Clip to bounds
    clipped = max(rule.lower, min(value, rule.upper))

    # Linear interpolation
    if rule.direction == "higher":
        score = (clipped - rule.lower) / (rule.upper - rule.lower)
    else:  # "lower" is better
        score = (rule.upper - clipped) / (rule.upper - rule.lower)

    return round(score * 100.0, 4)


def compute_ta_indicators(df: pd.DataFrame, config: dict[str, Any]) -> dict[str, float]:
    """Compute all TA indicators from OHLCV DataFrame.

    Args:
        df: DataFrame with columns [time, open, high, low, close, volume].
        config: TA config section from scoring.yaml.

    Returns:
        Dict of indicator name -> raw value.
    """
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)

    ma_windows = config["ma_windows"]
    indicators: dict[str, float] = {}

    # Price vs MA200
    ma200 = compute_ma(close, ma_windows[2])
    if ma200.iloc[-1] and ma200.iloc[-1] > 0:
        indicators["price_ma200"] = (close.iloc[-1] / ma200.iloc[-1]) - 1.0

    # MA20 vs MA50 cross
    ma20 = compute_ma(close, ma_windows[0])
    ma50 = compute_ma(close, ma_windows[1])
    if ma50.iloc[-1] and ma50.iloc[-1] > 0:
        indicators["ma20_ma50"] = (ma20.iloc[-1] / ma50.iloc[-1]) - 1.0

    # RSI
    rsi = compute_rsi(close, config["rsi_window"])
    if not np.isnan(rsi.iloc[-1]):
        indicators["rsi14"] = rsi.iloc[-1]

    # MACD histogram as % of price
    macd_cfg = config["macd"]
    _, _, histogram = compute_macd(close, macd_cfg["fast"], macd_cfg["slow"], macd_cfg["signal"])
    if close.iloc[-1] > 0 and not np.isnan(histogram.iloc[-1]):
        indicators["macd_histogram_pct"] = histogram.iloc[-1] / close.iloc[-1]

    # Volume ratio (20-day avg vs 60-day avg)
    vol_windows = config["volume_windows"]
    vol20 = volume.rolling(vol_windows[0]).mean().iloc[-1]
    vol60 = volume.rolling(vol_windows[1]).mean().iloc[-1]
    if vol60 > 0:
        indicators["volume20_volume60"] = vol20 / vol60

    # ATR / Close (volatility)
    atr = compute_atr(high, low, close, config["atr_window"], config.get("atr_method", "wilder"))
    if close.iloc[-1] > 0 and not np.isnan(atr.iloc[-1]):
        indicators["atr_close"] = atr.iloc[-1] / close.iloc[-1]

    return indicators


def window_gaps(own_dates: list, calendar: list, sessions: int) -> int:
    """Market sessions missing between the first and last of the stock's last ``sessions``."""
    window = sorted(own_dates)[-sessions:]
    if not window:
        return 0
    own = set(window)
    return sum(1 for d in calendar if window[0] <= d <= window[-1] and d not in own)


def score_ta(
    df: pd.DataFrame,
    config: dict[str, Any],
    calendar: list | None = None,
    min_traded_value_vnd: float | None = None,
    price_unit_multiplier: float = 1000,
) -> TAResult:
    """Compute TA score from OHLCV data (the stock's own sessions, never filled).

    Each indicator needs ``min_sessions`` own sessions. With a market ``calendar`` (dates
    any stock traded), sessions missing inside an indicator's window are counted: more
    than ``max_gap_fraction`` of the window makes it unavailable, any gap is flagged
    (BSR/MCH exchange transfers). Without a calendar the gap rule is reported as unchecked.
    """
    ta_config = config["ta"]
    metrics_config = ta_config["metrics"]
    reasons: list[str] = []
    breakdown: dict[str, Any] = {}
    flags: list[str] = []
    sessions = 0 if df is None else len(df)
    if df is None or sessions < 2:
        return TAResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=[f"Not enough price sessions ({sessions})"],
            breakdown={"_summary": {"sessions": sessions, "flags": flags}},
        )
    own_dates = list(pd.to_datetime(df["time"]).dt.date) if "time" in df else []
    if calendar is None or not own_dates:
        flags.append("TA_GAP_RULE_UNCHECKED")
        calendar = None
    calendar = sorted(pd.to_datetime(pd.Series(calendar)).dt.date) if calendar else None

    try:
        indicators = compute_ta_indicators(df, ta_config)
    except Exception as e:
        logger.error("TA indicator computation failed: %s", e)
        return TAResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=[f"Indicator computation error: {e}"],
            breakdown={},
        )

    total_weight = 0.0
    weighted_score = 0.0
    available_metrics = 0
    missing_metrics: list[str] = []

    max_gap = ta_config.get("max_gap_fraction", 0.10)
    for metric_name, rule_dict in metrics_config.items():
        rule = MetricRule.model_validate(rule_dict)
        raw_value = indicators.get(metric_name)
        needed = rule.min_sessions or 1
        gaps = window_gaps(own_dates, calendar, needed) if calendar else None
        reason = None
        if sessions < needed:
            reason = f"Need {needed} sessions, have {sessions}"
        elif gaps is not None and gaps > max_gap * needed:
            reason = f"{gaps} market sessions missing in the {needed}-session window"
        elif raw_value is None or not np.isfinite(raw_value):
            reason = "Indicator not available"
        if gaps:
            flags.append(f"TA_GAP_IN_WINDOW:{metric_name}:{gaps}")

        if reason is not None:
            missing_metrics.append(metric_name)
            breakdown[metric_name] = {
                "raw": None,
                "score": None,
                "weight": rule.weight,
                "status": "N/A",
                "reason": reason,
                "min_sessions": needed,
                "gap_sessions": gaps,
            }
            continue

        normalized = normalize_metric(raw_value, rule)
        if np.isnan(normalized):
            missing_metrics.append(metric_name)
            breakdown[metric_name] = {
                "raw": raw_value,
                "score": None,
                "weight": rule.weight,
                "status": "N/A",
                "reason": "Normalization returned NaN",
            }
            continue

        weighted_score += normalized * rule.weight
        total_weight += rule.weight
        available_metrics += 1
        breakdown[metric_name] = {
            "raw": round(raw_value, 6),
            "score": normalized,
            "weight": rule.weight,
            "weighted_contribution": round(normalized * rule.weight, 4),
            "min_sessions": needed,
            "gap_sessions": gaps,
            "session": own_dates[-1].isoformat() if own_dates else None,
        }

    if missing_metrics:
        reasons.append(f"Missing TA metrics: {', '.join(missing_metrics)}")

    window = ta_config.get("liquidity_window", 20)
    tail = df.tail(window)
    liquidity = (
        float((tail.close.astype(float) * price_unit_multiplier * tail.volume.astype(float)).mean())
        if len(tail) == window
        else None
    )
    if liquidity is None:
        flags.append("LIQUIDITY_UNKNOWN")
    elif min_traded_value_vnd is not None and liquidity < min_traded_value_vnd:
        flags.append("LOW_LIQUIDITY")

    # Determine status based on available data
    if available_metrics == 0:
        return TAResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=["No TA metrics could be computed", *reasons],
            breakdown={
                **breakdown,
                "_summary": {"sessions": sessions, "flags": flags, "liquidity_vnd": liquidity},
            },
        )

    if total_weight < 0.99:
        # Some metrics missing - PARTIAL_ANALYSIS, do NOT redistribute
        score = None
        status = "PARTIAL_ANALYSIS"
        reasons.append(
            f"Total weight coverage: {total_weight:.2%} "
            f"(missing weight NOT redistributed per policy)"
        )
    else:
        score = weighted_score
        status = "COMPLETE"

    # Clamp to 0-100
    score = max(0.0, min(100.0, score)) if score is not None else None

    breakdown["_summary"] = {
        "total_weight_covered": round(total_weight, 4),
        "available_metrics": available_metrics,
        "total_metrics": len(metrics_config),
        "final_score": round(score, 4) if score is not None else None,
        "sessions": sessions,
        "last_session": own_dates[-1].isoformat() if own_dates else None,
        "liquidity_vnd": round(liquidity) if liquidity is not None else None,
        "flags": flags,
    }

    return TAResult(
        score=round(score, 4) if score is not None else None,
        status=status,
        reasons=reasons,
        breakdown=breakdown,
    )
