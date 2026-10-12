"""Golden TA: hand loops (scripts/golden_ta.py) and TA-Lib agree with the TA engine.

Synthetic deterministic bars only; the same hand formulas are run on real VCI bars by
``python -m scripts.golden_ta`` (output git-ignored).
"""

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from backend.app.analysis.ta import (
    compute_atr,
    compute_ma,
    compute_macd,
    compute_rsi,
    compute_ta_indicators,
    score_ta,
)
from backend.app.core.config import load_settings
from scripts.golden_ta import hand_indicators, hand_score

SETTINGS = load_settings()
TA = SETTINGS.scoring["ta"]


def synthetic_bars(sessions: int = 260) -> pd.DataFrame:
    start = date(2025, 1, 2)
    rows = []
    for t in range(sessions):
        close = 50 + 6 * math.sin(t / 9) + 0.04 * t + 1.5 * math.cos(t / 2.3)
        spread = 0.6 + 0.3 * abs(math.sin(t / 5))
        rows.append(
            {
                "time": start + timedelta(days=t),
                "open": close - 0.2 * math.sin(t),
                "high": close + spread,
                "low": close - spread,
                "close": close,
                "volume": 1_000_000 + 400_000 * math.sin(t / 7) + 1_000 * t,
            }
        )
    return pd.DataFrame(rows)


def test_engine_matches_hand_loops_on_every_indicator_and_score():
    frame = synthetic_bars()
    hand = hand_indicators(frame.to_dict("records"), TA)
    system = compute_ta_indicators(frame, TA)
    assert set(hand) == set(system)
    for name, value in hand.items():
        assert system[name] == pytest.approx(value, rel=1e-9, abs=1e-12), name
    scores, total = hand_score(hand, TA["metrics"])
    result = score_ta(frame, SETTINGS.scoring)
    assert result.status == "COMPLETE"
    for name, value in scores.items():
        assert result.breakdown[name]["score"] == pytest.approx(value, abs=1e-4), name
    assert result.score == pytest.approx(total, abs=1e-4)


def test_wilder_atr_known_values():
    # TR = [-, 2, 3, 4, 1]; seed (n=2) = (2+3)/2 = 2.5; then (2.5+4)/2 = 3.25; (3.25+1)/2 = 2.125
    high = pd.Series([10.0, 11.0, 12.0, 14.0, 12.5])
    low = pd.Series([9.0, 9.0, 9.0, 10.0, 11.5])
    close = pd.Series([10.0, 10.0, 11.0, 12.0, 12.0])
    atr = compute_atr(high, low, close, window=2)
    assert atr.isna().tolist() == [True, True, False, False, False]
    assert atr.iloc[2:].tolist() == pytest.approx([2.5, 3.25, 2.125])
    simple = compute_atr(high, low, close, window=2, method="sma")
    assert simple.iloc[2:].tolist() == pytest.approx([2.5, 3.5, 2.5])
    with pytest.raises(ValueError):
        compute_atr(high, low, close, window=2, method="ema")


def test_indicators_match_ta_lib_after_warm_up():
    talib = pytest.importorskip("talib")
    frame = synthetic_bars(400)
    close = frame.close.to_numpy(float)
    high, low = frame.high.to_numpy(float), frame.low.to_numpy(float)
    tail = slice(-150, None)  # after warm-up of the exponential averages

    def same(ours, ref, tol):
        ours, ref = np.asarray(ours, float)[tail], np.asarray(ref, float)[tail]
        assert np.nanmax(np.abs(ours - ref)) <= tol

    for window in TA["ma_windows"]:
        same(compute_ma(frame.close, window), talib.SMA(close, window), 1e-9)
    same(compute_rsi(frame.close, TA["rsi_window"]), talib.RSI(close, TA["rsi_window"]), 1e-6)
    m = TA["macd"]
    _, _, ours_hist = compute_macd(frame.close, m["fast"], m["slow"], m["signal"])
    same(ours_hist, talib.MACD(close, m["fast"], m["slow"], m["signal"])[2], 1e-6)
    atr = compute_atr(frame.high, frame.low, frame.close, TA["atr_window"], TA["atr_method"])
    # Wilder ATR is seeded identically, so it matches from the first defined value.
    ref = talib.ATR(high, low, close, TA["atr_window"])
    assert np.isnan(atr.to_numpy()).tolist() == np.isnan(ref).tolist()
    assert np.nanmax(np.abs(atr.to_numpy() - ref)) <= 1e-9
