"""Phân tích kỹ thuật trên chuỗi giá ngày (giá điều chỉnh, đơn vị nghìn đồng)."""

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
import pandas_ta as ta

from app.models import StockPrice

TRADING_DAYS = 252
RETURN_WINDOWS = {"1M": 21, "3M": 63, "6M": 126, "1Y": 252}


def prices_to_frame(prices: Sequence[StockPrice]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": [p.trade_date for p in prices],
            "open": [p.open for p in prices],
            "high": [p.high for p in prices],
            "low": [p.low for p in prices],
            "close": [p.close for p in prices],
            "volume": [p.volume for p in prices],
        }
    )


def warm_up() -> None:
    """pandas-ta dùng numba: lần gọi đầu mất ~3s để biên dịch JIT -> gọi trước khi nhận request."""
    close = pd.Series(np.linspace(10, 20, 260))
    ta.rsi(close, length=14)
    ta.macd(close, fast=12, slow=26, signal=9)
    ta.sma(close, length=200)


def _f(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) or math.isinf(value) else round(value, digits)


class TechnicalService:
    def indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Thêm cột MA20/50/200, RSI14, MACD(12,26,9) vào DataFrame giá (sắp xếp tăng dần theo ngày)."""
        out = df.copy()
        close = out["close"].astype(float)
        for length in (20, 50, 200):
            out[f"ma{length}"] = ta.sma(close, length=length) if len(close) >= length else np.nan
        out["rsi14"] = ta.rsi(close, length=14) if len(close) > 14 else np.nan
        macd = ta.macd(close, fast=12, slow=26, signal=9) if len(close) > 35 else None
        if macd is not None:
            out["macd"] = macd["MACD_12_26_9"]
            out["macd_signal"] = macd["MACDs_12_26_9"]
            out["macd_hist"] = macd["MACDh_12_26_9"]
        else:
            out["macd"] = out["macd_signal"] = out["macd_hist"] = np.nan
        out["volume_ma20"] = out["volume"].rolling(20).mean()
        return out

    def analyze(self, df: pd.DataFrame) -> dict[str, Any]:
        if df.empty:
            raise ValueError("Không có dữ liệu giá")
        data = self.indicators(df)
        last, prev = data.iloc[-1], data.iloc[-2] if len(data) > 1 else data.iloc[-1]
        close = data["close"].astype(float)

        trend = self._trend(last)
        signals: list[dict[str, str]] = []
        score = 0.0

        # 1) Xu hướng (40đ)
        score += {"UPTREND": 40, "SIDEWAYS": 20, "DOWNTREND": 0}[trend["state"]]
        signals.append({"type": trend["bias"], "message": trend["reason"]})

        # 2) MACD (30đ): histogram dương + đang mở rộng
        hist, prev_hist = last["macd_hist"], prev["macd_hist"]
        if not pd.isna(hist):
            if hist > 0:
                score += 20
            if not pd.isna(prev_hist) and hist > prev_hist:
                score += 10
            crossed = self._macd_cross(data)
            if crossed:
                signals.append(crossed)
            else:
                signals.append(
                    {
                        "type": "bullish" if hist > 0 else "bearish",
                        "message": f"MACD {'trên' if hist > 0 else 'dưới'} đường tín hiệu, histogram "
                        f"{'mở rộng' if not pd.isna(prev_hist) and abs(hist) > abs(prev_hist) else 'thu hẹp'}",
                    }
                )

        # 3) RSI (20đ)
        rsi = last["rsi14"]
        if not pd.isna(rsi):
            if rsi > 70:
                signals.append({"type": "bearish", "message": f"RSI {rsi:.0f} - vùng quá mua, rủi ro điều chỉnh"})
            elif rsi >= 50:
                score += 20
                signals.append({"type": "bullish", "message": f"RSI {rsi:.0f} - động lượng tăng"})
            elif rsi >= 30:
                score += 10
                signals.append({"type": "neutral", "message": f"RSI {rsi:.0f} - động lượng yếu"})
            else:
                score += 10
                signals.append({"type": "bullish", "message": f"RSI {rsi:.0f} - vùng quá bán, có thể hồi phục"})

        # 4) Giá so với MA20 (10đ)
        if not pd.isna(last["ma20"]) and last["close"] > last["ma20"]:
            score += 10

        # Khối lượng bất thường
        vol_ratio = last["volume"] / last["volume_ma20"] if last["volume_ma20"] else None
        if vol_ratio and vol_ratio >= 1.5:
            up = last["close"] >= prev["close"]
            signals.append(
                {
                    "type": "bullish" if up else "bearish",
                    "message": f"Khối lượng gấp {vol_ratio:.1f} lần TB20 phiên khi giá {'tăng' if up else 'giảm'}",
                }
            )

        year = close.iloc[-TRADING_DAYS:]
        log_returns = np.log(year / year.shift(1)).dropna()
        running_max = year.cummax()

        return {
            "as_of": last["date"],
            "price": {
                "close": _f(last["close"]),
                "change": _f(last["close"] - prev["close"]),
                "change_pct": _f((last["close"] / prev["close"] - 1) * 100),
                "volume": int(last["volume"]),
                "avg_volume_20d": _f(last["volume_ma20"], 0),
                "high_52w": _f(year.max()),
                "low_52w": _f(year.min()),
            },
            "returns_pct": {
                k: _f((close.iloc[-1] / close.iloc[-n - 1] - 1) * 100) if len(close) > n else None
                for k, n in RETURN_WINDOWS.items()
            },
            "risk": {
                "volatility_1y_pct": _f(log_returns.std() * math.sqrt(TRADING_DAYS) * 100),
                "max_drawdown_1y_pct": _f(((year / running_max) - 1).min() * 100),
            },
            "indicators": {
                "rsi14": _f(rsi),
                "macd": _f(last["macd"], 3),
                "macd_signal": _f(last["macd_signal"], 3),
                "macd_hist": _f(hist, 3),
                "ma20": _f(last["ma20"]),
                "ma50": _f(last["ma50"]),
                "ma200": _f(last["ma200"]),
            },
            "trend": trend["state"],
            "signals": signals,
            "score": round(score),
        }

    @staticmethod
    def _trend(last: pd.Series) -> dict[str, str]:
        """UPTREND khi giá > MA50 > MA200; DOWNTREND khi giá < MA50 < MA200.

        Mã mới niêm yết chưa đủ 200 phiên thì dùng MA20/MA50.
        """
        close = last["close"]
        fast, slow, label = ("ma50", "ma200", "MA50/MA200")
        if pd.isna(last["ma200"]):
            fast, slow, label = ("ma20", "ma50", "MA20/MA50")
        if pd.isna(last[slow]):
            return {"state": "SIDEWAYS", "bias": "neutral", "reason": "Chưa đủ dữ liệu để xác định xu hướng"}
        if close > last[fast] > last[slow]:
            return {"state": "UPTREND", "bias": "bullish", "reason": f"Giá nằm trên {label}, các đường MA xếp tăng"}
        if close < last[fast] < last[slow]:
            return {"state": "DOWNTREND", "bias": "bearish", "reason": f"Giá nằm dưới {label}, các đường MA xếp giảm"}
        return {"state": "SIDEWAYS", "bias": "neutral", "reason": f"Giá và {label} đan xen - đi ngang/chưa rõ xu hướng"}

    @staticmethod
    def _macd_cross(data: pd.DataFrame, lookback: int = 3) -> dict[str, str] | None:
        """Tín hiệu MACD cắt đường tín hiệu trong `lookback` phiên gần nhất."""
        hist = data["macd_hist"].dropna()
        if len(hist) < lookback + 1:
            return None
        recent = hist.iloc[-(lookback + 1):]
        signs = np.sign(recent.to_numpy())
        for i in range(len(signs) - 1, 0, -1):
            if signs[i] > 0 >= signs[i - 1]:
                return {"type": "bullish", "message": "MACD vừa cắt lên đường tín hiệu (tín hiệu mua)"}
            if signs[i] < 0 <= signs[i - 1]:
                return {"type": "bearish", "message": "MACD vừa cắt xuống đường tín hiệu (tín hiệu bán)"}
        return None
