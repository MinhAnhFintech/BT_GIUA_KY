"""Deterministic mechanism fixtures. No market data or real ticker symbols."""

from __future__ import annotations

import hashlib
import json
from time import perf_counter

import numpy as np
import pandas as pd

from backend.app.backtest.engine import _close_at, runtime_versions
from backend.app.backtest.walk_forward import evaluate


def make_panel(config, relation="known", start=None, end=None):
    if relation not in {"known", "random"}:
        raise ValueError("Unknown synthetic relation")
    cfg = config["synthetic"]
    start = pd.Timestamp(start or cfg["start"])
    stop = pd.Timestamp(end) if end else start + pd.DateOffset(years=cfg["years"])
    days = pd.bdate_range(start, stop, inclusive="left")
    if len(days) < config["liquidity_window"] + 60:
        raise ValueError("Synthetic window too short")
    # These are artificial business-day sessions, NOT a verified HOSE calendar.
    calendar = list(days.strftime("%Y-%m-%d"))
    symbols = [f"SIM{i:02}" for i in range(cfg["symbols"])]
    rng = np.random.default_rng(config["seed"])
    innovations = np.random.default_rng(config["seed"] + 1)
    prices = np.empty((len(days), len(symbols)))
    prices[0] = rng.uniform(*cfg["start_price_vnd"], size=len(symbols))
    signals = [max(config["liquidity_window"], cfg["warmup_sessions"])]
    signals += [
        i for i in range(signals[0] + 1, len(days) - 1) if days[i].month != days[i + 1].month
    ]
    signals = sorted(set(signals))
    noise = innovations.normal(0, cfg["daily_volatility"], size=prices.shape)
    drifts = np.zeros_like(prices)
    observations = []
    for number, (i, j) in enumerate(zip(signals, signals[1:], strict=False)):
        fa = rng.uniform(0, 100, len(symbols))
        ta = np.clip(fa + rng.normal(0, cfg["fa_noise"], len(symbols)), 0, 100)
        peak = rng.random(len(symbols)) < cfg["peak_share"]
        inflated = np.where(peak, np.minimum(100, fa + 25), fa)
        # Future innovations are generated independently of predictor noise.
        alpha = cfg["monthly_alpha"] * (fa - 50) / 25 if relation == "known" else 0
        drifts[i + 2 : j + 2] = alpha / (j - i)
        for k, symbol in enumerate(symbols):
            if k == len(symbols) - 1 and number < cfg["late_joiner_after_months"]:
                continue
            observations.append(
                {
                    "date": calendar[i],
                    "execution_date": calendar[i + 1],
                    "next_execution_date": calendar[j + 1],
                    "symbol": symbol,
                    "FA_on": float(fa[k]),
                    "FA_off": float(inflated[k]),
                    "TA": float(ta[k]),
                    "status": "COMPLETE",
                    "membership_basis": "SYNTHETIC",
                    "known_at": _close_at(days[i].date()).isoformat(),
                    "liquidity_sessions": 20,
                }
            )
    for i in range(1, len(days)):
        prices[i] = prices[i - 1] * np.exp(drifts[i] + noise[i])
    bars = []
    volumes = np.full(len(symbols), cfg["volume_shares"], dtype=float)
    volumes[0] = cfg["illiquid_volume_shares"]
    for i, day in enumerate(calendar):
        for k, symbol in enumerate(symbols):
            bars.append(
                {
                    "date": day,
                    "symbol": symbol,
                    "open": float(prices[i, k]),
                    "close": float(prices[i, k]),
                    "volume": float(volumes[k]),
                }
            )
    by_date = {day: i for i, day in enumerate(calendar)}
    for row in observations:
        i, j = by_date[row["execution_date"]], by_date[row["next_execution_date"]]
        k = symbols.index(row["symbol"])
        row["forward_return"] = float(prices[j, k] / prices[i, k] - 1)
        n = config["liquidity_window"]
        at = by_date[row["date"]]
        row["liquidity_sessions"] = min(n, at + 1)
        row["average_daily_value_vnd"] = float(np.mean(prices[at - n + 1 : at + 1, k]) * volumes[k])
    return observations, bars, calendar


def run_synthetic(settings, request=None, control=None):
    request = request or {}
    allowed = {
        "start_date",
        "end_date",
        "dataset",
        "relation",
        "mode",
        "top_n",
        "symbols",
        "rebalance",
        "buy_fee",
        "sell_fee",
        "sell_tax",
        "slippage",
    }
    if set(request) - allowed:
        raise ValueError("Unsupported synthetic parameters")
    config = dict(settings.backtest)
    for k in ("top_n", "buy_fee", "sell_fee", "sell_tax", "slippage"):
        if request.get(k) is not None:
            config[k] = request[k]
    if request.get("mode", "S_ex_news") != "S_ex_news":
        raise ValueError("Historical NEWS is unavailable; synthetic uses S_ex_news only")
    if request.get("rebalance", "monthly") != "monthly":
        raise ValueError("Synthetic fixture currently uses monthly periods")
    started = perf_counter()
    panel, bars, calendar = make_panel(
        config, request.get("relation", "known"), request.get("start_date"), request.get("end_date")
    )
    result = evaluate(
        panel,
        bars,
        calendar,
        config,
        settings.data_requirements["min_average_daily_value_vnd"],
        control,
    )
    result.update(
        {
            "dataset": "SYNTHETIC",
            "source": "SYNTHETIC",
            "mode": "S_ex_news",
            "relation": request.get("relation", "known"),
            "label": "SYNTHETIC — kiểm tra cơ chế, không phải bằng chứng hiệu quả",
            "start_date": calendar[0],
            "end_date": calendar[-1],
            "seed": config["seed"],
            "runtime_versions": runtime_versions(),
            "seconds": round(perf_counter() - started, 3),
            "data_hash": hashlib.sha256(
                json.dumps({"panel": panel, "bars": bars}, sort_keys=True).encode()
            ).hexdigest(),
            "config_hash": hashlib.sha256(
                json.dumps(
                    {"config": config, "request": request, "settings_hash": settings.config_hash},
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
            "config_snapshot": {"effective_backtest": config, "request": request},
            "input_record_ids": {"synthetic_bars": len(bars), "synthetic_panel_rows": len(panel)},
        }
    )
    result["limitations"].insert(0, result["label"])
    return result
