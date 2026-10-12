"""Cross-check the TA indicators against TA-Lib on stored VCI bars.

For every symbol the system's own series (backend.app.analysis.ta) and TA-Lib's are computed
on the same point-in-time bars; deviations are measured over the last ``--sessions`` sessions
where both are defined (after warm-up). Writes docs/TA_CROSSCHECK.md (VCI-derived values:
internal use, git-ignored).

    python scripts/ta_crosscheck.py --as-of 2026-10-10
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def ours(df: pd.DataFrame, config: dict) -> dict[str, pd.Series]:
    from backend.app.analysis.ta import compute_atr, compute_ma, compute_macd, compute_rsi

    close, volume = df.close.astype(float), df.volume.astype(float)
    m = config["macd"]
    _, _, hist = compute_macd(close, m["fast"], m["slow"], m["signal"])
    v20, v60 = config["volume_windows"]
    return {
        "ma20": compute_ma(close, 20),
        "ma50": compute_ma(close, 50),
        "ma200": compute_ma(close, 200),
        "rsi14": compute_rsi(close, config["rsi_window"]),
        "macd_hist": hist,
        "atr14": compute_atr(
            df.high.astype(float),
            df.low.astype(float),
            close,
            config["atr_window"],
            config.get("atr_method", "wilder"),
        ),
        "volume_ratio": volume.rolling(v20).mean() / volume.rolling(v60).mean(),
    }


def reference(df: pd.DataFrame, config: dict) -> dict[str, pd.Series]:
    import talib

    close = df.close.astype(float).to_numpy()
    high, low = df.high.astype(float).to_numpy(), df.low.astype(float).to_numpy()
    volume = df.volume.astype(float).to_numpy()
    m = config["macd"]
    _, _, hist = talib.MACD(close, m["fast"], m["slow"], m["signal"])
    v20, v60 = config["volume_windows"]
    out = {
        "ma20": talib.SMA(close, 20),
        "ma50": talib.SMA(close, 50),
        "ma200": talib.SMA(close, 200),
        "rsi14": talib.RSI(close, config["rsi_window"]),
        "macd_hist": hist,
        "atr14": talib.ATR(high, low, close, 14),
        "volume_ratio": talib.SMA(volume, v20) / talib.SMA(volume, v60),
    }
    return {k: pd.Series(v, index=df.index) for k, v in out.items()}


# How each deviation is expressed: points of RSI, % of price, or relative %.
UNITS = {
    "ma20": "rel",
    "ma50": "rel",
    "ma200": "rel",
    "rsi14": "points",
    "macd_hist": "pct_price",
    "atr14": "rel",
    "volume_ratio": "rel",
}


def deviations(df: pd.DataFrame, config: dict, sessions: int) -> dict[str, float]:
    a, b = ours(df, config), reference(df, config)
    close = df.close.astype(float)
    result = {}
    for name, unit in UNITS.items():
        both = a[name].notna() & b[name].notna()
        idx = both[both].index[-sessions:]
        diff = (a[name][idx] - b[name][idx]).abs()
        if unit == "rel":
            diff = diff / b[name][idx].abs().replace(0, np.nan) * 100
        elif unit == "pct_price":
            diff = diff / close[idx] * 100
        result[name] = float(diff.max()) if len(diff) else float("nan")
        result[name + "_last"] = float(diff.iloc[-1]) if len(diff) else float("nan")
    return result


def load(symbol: str, as_of: date, settings) -> pd.DataFrame:
    from backend.app.analysis.service import cutoff_for
    from backend.app.data.store import get_prices

    cutoff, price_as_of = cutoff_for(as_of, settings)
    df = get_prices(
        symbol,
        as_of - timedelta(days=2240),
        price_as_of,
        known_at=cutoff,
        source=settings.sources["provider_source"],
    )
    return df.reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 10))
    parser.add_argument("--sessions", type=int, default=250)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "TA_CROSSCHECK.md")
    args = parser.parse_args()

    import talib

    from backend.app.core.config import load_settings

    settings = load_settings()
    config = settings.scoring["ta"]
    rows = {}
    for stock in settings.universe.selected:
        df = load(stock.symbol, args.as_of, settings)
        if len(df) >= 300:
            rows[stock.symbol] = deviations(df, config, args.sessions)
    table = pd.DataFrame(rows).T
    worst = {name: (table[name].max(), table[name].idxmax()) for name in UNITS}
    unit_label = {
        "rel": "% tương đối",
        "points": "điểm RSI",
        "pct_price": "% giá đóng cửa",
    }
    lines = [
        "# Đối chiếu chỉ báo TA với TA-Lib",
        "",
        f"as_of {args.as_of}, nguồn vnstock/VCI (bản tải mới nhất mỗi phiên, point-in-time), "
        f"TA-Lib {talib.__version__}. Sai lệch đo trên {args.sessions} phiên cuối mà cả hai "
        f"cùng xác định (sau giai đoạn khởi động), {len(table)} mã.",
        "",
        "Tái tạo: `python scripts/ta_crosscheck.py --as-of 2026-10-10`",
        "",
        "## Sai lệch tối đa trên toàn bộ mã",
        "",
        "| Chỉ báo | Đơn vị sai lệch | Tối đa (cửa sổ) | Mã | Tối đa tại phiên cuối |",
        "|---|---|---:|---|---:|",
    ]
    for name, unit in UNITS.items():
        value, symbol = worst[name]
        lines.append(
            f"| {name} | {unit_label[unit]} | {value:.3g} | {symbol} | "
            f"{table[name + '_last'].max():.3g} |"
        )
    lines += ["", "## Theo mã (tối đa trong cửa sổ)", ""]
    lines.append("| Mã | " + " | ".join(UNITS) + " |")
    lines.append("|---|" + "---:|" * len(UNITS))
    for symbol, row in table.iterrows():
        lines.append(f"| {symbol} | " + " | ".join(f"{row[n]:.3g}" for n in UNITS) + " |")
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:20]))


if __name__ == "__main__":
    main()
