"""Golden TA check: recompute one stock's TA indicators and score by hand.

  python -m scripts.golden_ta [--symbol FPT] [--as-of 2026-10-10]
  # -> docs/GOLDEN_TA.md (VCI-derived, git-ignored); exit 1 on mismatch

Independent of backend.app.analysis.ta: bars are read with plain SQL (newest vintage per
session known at the cutoff of as_of), every indicator is a plain-Python loop over the
definitions in config/scoring.yaml, and only the final comparison calls score_ta.
``hand_indicators`` and ``hand_score`` are also used by backend/tests/test_ta_golden.py on
synthetic bars.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from backend.app.core.config import PROJECT_ROOT, load_settings

OUTPUT = PROJECT_ROOT / "docs" / "GOLDEN_TA.md"
TOLERANCE = 1e-9


def sma_last(values: list[float], window: int) -> float:
    return sum(values[-window:]) / window


def ewm_adjusted_last(values: list[float], alpha: float) -> float:
    """pandas ewm(adjust=True) at the last point: sum w^k x_{t-k} / sum w^k, w = 1 - alpha."""
    w, num, den = 1 - alpha, 0.0, 0.0
    for k, x in enumerate(reversed(values)):
        num += w**k * x
        den += w**k
    return num / den


def ewm_adjusted_series(values: list[float], alpha: float) -> list[float]:
    return [ewm_adjusted_last(values[: i + 1], alpha) for i in range(len(values))]


def hand_indicators(bars: list[dict], config: dict) -> dict[str, float]:
    """Last-session TA indicators from OHLCV dicts (oldest first), by explicit loops."""
    close = [float(b["close"]) for b in bars]
    high = [float(b["high"]) for b in bars]
    low = [float(b["low"]) for b in bars]
    volume = [float(b["volume"]) for b in bars]
    ma20, ma50, ma200 = (sma_last(close, w) for w in config["ma_windows"])
    # RSI: first change undefined -> gain/loss 0 (as pandas where on NaN); smoothing
    # ewm(com=n-1) = alpha 1/n, adjusted weights.
    n = config["rsi_window"]
    gains = [0.0] + [max(close[i] - close[i - 1], 0.0) for i in range(1, len(close))]
    losses = [0.0] + [max(close[i - 1] - close[i], 0.0) for i in range(1, len(close))]
    avg_gain, avg_loss = ewm_adjusted_last(gains, 1 / n), ewm_adjusted_last(losses, 1 / n)
    rsi = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    # MACD: EMA(span) alpha 2/(span+1); the signal starts where the slow EMA is defined.
    m = config["macd"]
    fast = ewm_adjusted_series(close, 2 / (m["fast"] + 1))
    slow = ewm_adjusted_series(close, 2 / (m["slow"] + 1))
    line = [f - s for f, s in zip(fast, slow, strict=True)][m["slow"] - 1 :]
    signal = ewm_adjusted_last(line, 2 / (m["signal"] + 1))
    histogram = line[-1] - signal
    # ATR (Wilder): TR needs the previous close; seed = mean of the first n TR.
    a = config["atr_window"]
    tr = [
        max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
        for i in range(1, len(close))
    ]
    atr = sum(tr[:a]) / a
    for value in tr[a:]:
        atr = (atr * (a - 1) + value) / a
    v20, v60 = config["volume_windows"]
    return {
        "price_ma200": close[-1] / ma200 - 1,
        "ma20_ma50": ma20 / ma50 - 1,
        "rsi14": rsi,
        "macd_histogram_pct": histogram / close[-1],
        "volume20_volume60": sma_last(volume, v20) / sma_last(volume, v60),
        "atr_close": atr / close[-1],
    }


def hand_score(indicators: dict[str, float], metrics: dict) -> tuple[dict[str, float], float]:
    scores = {}
    for name, rule in metrics.items():
        x = min(max(indicators[name], rule["lower"]), rule["upper"])
        share = (x - rule["lower"]) / (rule["upper"] - rule["lower"])
        scores[name] = 100 * (share if rule["direction"] == "higher" else 1 - share)
    return scores, sum(scores[k] * metrics[k]["weight"] for k in metrics)


def load_bars(db: sqlite3.Connection, symbol: str, cutoff: str, start: date, end: date):
    rows = db.execute(
        """select as_of_date, open, high, low, close, volume from price_bars
           where symbol=? and source='vnstock/VCI' and available_at <= ?
             and as_of_date between ? and ? order by fetched_at""",
        (symbol, cutoff, start.isoformat(), end.isoformat()),
    ).fetchall()
    bars = {}
    for day, o, h, lo, c, v in rows:  # later vintage overwrites earlier
        bars[day] = {"time": day, "open": o, "high": h, "low": lo, "close": c, "volume": v}
    return [bars[d] for d in sorted(bars)]


def golden(symbol: str, as_of: date) -> dict:
    import pandas as pd

    from backend.app.analysis.service import cutoff_for
    from backend.app.analysis.ta import score_ta
    from backend.app.data import store

    settings = load_settings()
    config = settings.scoring["ta"]
    cutoff = (
        datetime.combine(as_of, time.max, ZoneInfo("Asia/Ho_Chi_Minh"))
        .astimezone(UTC)
        .replace(tzinfo=None)
        .isoformat(sep=" ")
    )
    start = as_of - timedelta(days=2240)  # same history window as analyze_cached
    db = sqlite3.connect(store.engine.url.database)
    bars = load_bars(db, symbol, cutoff, start, as_of)
    hand = hand_indicators(bars, config)
    hand_scores, hand_total = hand_score(hand, config["metrics"])

    known_at, price_as_of = cutoff_for(as_of, settings)
    frame = store.get_prices(
        symbol, start, price_as_of, known_at=known_at, source=settings.sources["provider_source"]
    )
    system = score_ta(frame, settings.scoring)
    rows = []
    for name in config["metrics"]:
        got = system.breakdown[name]
        rows.append(
            {
                "metric": name,
                "hand_value": hand[name],
                "system_value": got["raw"],
                "hand_score": hand_scores[name],
                "system_score": got["score"],
                "weight": config["metrics"][name]["weight"],
            }
        )
    ok = (
        len(frame) == len(bars)
        and all(abs(r["hand_value"] - r["system_value"]) <= 1e-6 for r in rows)
        and all(abs(r["hand_score"] - r["system_score"]) <= 1e-3 for r in rows)
        and system.score is not None
        and abs(hand_total - system.score) <= 1e-3
    )
    last = bars[-1]
    return {
        "symbol": symbol,
        "as_of": as_of,
        "sessions": len(bars),
        "system_sessions": len(frame),
        "first": bars[0]["time"],
        "last": last,
        "closes_tail": [round(float(b["close"]), 4) for b in bars[-5:]],
        "rows": rows,
        "hand_total": hand_total,
        "system_total": system.score,
        "status": system.status,
        "ok": ok,
        "pandas": pd.__version__,
    }


def render(result: dict, config: dict) -> str:
    last = result["last"]
    lines = [
        f"# Golden TA: {result['symbol']} tại {result['as_of']}",
        "",
        "Tính tay bằng vòng lặp Python thuần trên các phiên đọc trực tiếp bằng SQL (bản tải "
        "mới nhất mỗi phiên đã biết tại mốc cắt), so với `score_ta` của hệ thống. Tái tạo: "
        f"`python -m scripts.golden_ta --symbol {result['symbol']} --as-of {result['as_of']}`.",
        "",
        f"- Số phiên: tay {result['sessions']}, hệ thống {result['system_sessions']} "
        f"({result['first']} → {last['time']}).",
        f"- Phiên cuối: đóng cửa {float(last['close']):g} nghìn VND, KL {int(last['volume']):,}; "
        f"5 giá đóng cửa cuối {result['closes_tail']}.",
        "",
        "## Công thức",
        "",
        "- MA_n = trung bình giản đơn n giá đóng cửa cuối; "
        f"price_ma200 = C/MA{config['ma_windows'][2]} − 1; ma20_ma50 = MA20/MA50 − 1.",
        f"- RSI{config['rsi_window']}: lãi/lỗ từng phiên, làm mượt hàm mũ α = 1/"
        f"{config['rsi_window']} (trọng số chuẩn hóa như pandas `ewm(adjust=True)`); "
        "RSI = 100 − 100/(1 + TB lãi/TB lỗ).",
        f"- MACD({config['macd']['fast']},{config['macd']['slow']},{config['macd']['signal']}): "
        "EMA α = 2/(span+1); histogram = MACD − signal; chỉ tiêu = histogram/C.",
        f"- ATR{config['atr_window']} (Wilder): TR = max(H−L, |H−C₋₁|, |L−C₋₁|); khởi tạo = TB "
        f"{config['atr_window']} TR đầu; ATR_t = (ATR_{{t−1}}·{config['atr_window'] - 1} + TR_t)/"
        f"{config['atr_window']}; chỉ tiêu = ATR/C.",
        f"- volume20_volume60 = TB khối lượng {config['volume_windows'][0]} phiên / "
        f"{config['volume_windows'][1]} phiên.",
        "- Điểm chỉ tiêu = 100 × (clip(x, lower, upper) − lower)/(upper − lower), đảo chiều "
        "nếu direction = lower; điểm TA = Σ trọng số × điểm.",
        "",
        "## Kết quả",
        "",
        "| Chỉ tiêu | Ngưỡng [lower, upper] | Giá trị tay | Giá trị hệ thống | Điểm tay | "
        "Điểm hệ thống | Trọng số | Đóng góp |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in result["rows"]:
        rule = config["metrics"][r["metric"]]
        lines.append(
            f"| {r['metric']} | [{rule['lower']}, {rule['upper']}] {rule['direction']} | "
            f"{r['hand_value']:.6f} | {r['system_value']:.6f} | {r['hand_score']:.4f} | "
            f"{r['system_score']:.4f} | {r['weight']:.2f} | {r['hand_score'] * r['weight']:.4f} |"
        )
    lines += [
        "",
        f"**Điểm TA: tay {result['hand_total']:.4f}, hệ thống {result['system_total']} "
        f"({result['status']}). {'KHỚP' if result['ok'] else 'LỆCH'}.**",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="FPT")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 10))
    args = parser.parse_args()
    result = golden(args.symbol.upper(), args.as_of)
    text = render(result, load_settings().scoring["ta"])
    OUTPUT.write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
