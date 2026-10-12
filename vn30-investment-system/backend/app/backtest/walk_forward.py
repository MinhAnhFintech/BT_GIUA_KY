"""Expanding-window evaluation of an immutable, precomputed point-in-time panel.

Forward returns are evaluation labels, never inputs to a signal. Synthetic inputs
exercise this machinery only; they are never evidence of market performance.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime

import numpy as np
import pandas as pd

from backend.app.backtest.engine import _close_at, simulate
from backend.app.jobs.control import NullControl


def spearman(scores, returns):
    if len(scores) < 3:
        return None
    a, b = pd.Series(scores).rank(), pd.Series(returns).rank()
    if a.nunique() < 2 or b.nunique() < 2:
        return None
    return float(a.corr(b))


def eligible_panel(panel, min_value, liquidity_window):
    """Reject future/ambiguous inputs; exclude incomplete or illiquid observations.

    Membership has already been established for the signal date by the real-data
    adapter. The basis is retained here and rechecked; synthetic is explicit.
    """
    accepted, excluded, identities = [], [], set()
    for row in panel:
        identity = row["date"], row["symbol"]
        if identity in identities:
            raise ValueError("Duplicate point-in-time panel row")
        identities.add(identity)
        cutoff = _close_at(pd.Timestamp(row["date"]).date())
        known = datetime.fromisoformat(row["known_at"])
        if known.tzinfo is None or known > cutoff:
            raise ValueError("Panel input known after signal close")
        if row["membership_basis"] not in {"VERIFIED_HISTORY", "OBSERVED_SNAPSHOT", "SYNTHETIC"}:
            raise ValueError("Unverified historical membership")
        if not row["date"] < row["execution_date"] < row["next_execution_date"]:
            raise ValueError("Forward label must start after signal and end after execution")
        reason = None
        if row.get("status") != "COMPLETE" or any(
            row.get(k) is None or not np.isfinite(row[k])
            for k in ("FA_on", "FA_off", "TA", "forward_return")
        ):
            reason = "PARTIAL_ANALYSIS"
        elif (
            row.get("liquidity_sessions", 0) < liquidity_window
            or row.get("average_daily_value_vnd") is None
            or not np.isfinite(row["average_daily_value_vnd"])
            or row["average_daily_value_vnd"] < min_value
        ):
            reason = "INSUFFICIENT_LIQUIDITY"
        if reason:
            excluded.append({"date": row["date"], "symbol": row["symbol"], "reason": reason})
        else:
            accepted.append(dict(row))
    return accepted, excluded


def _quality(rows, weights, cap):
    scores = [
        sum(row["FA_" + cap] * w if k == "FA" else row[k] * w for k, w in weights.items())
        for row in rows
    ]
    returns = [row["forward_return"] for row in rows]
    n = 5 if len(rows) >= 10 else 3
    order = sorted(range(len(rows)), key=lambda i: (scores[i], rows[i]["symbol"]))
    groups = np.array_split(order, n)
    quantiles = [
        float(np.mean([returns[i] for i in group])) if len(group) else None for group in groups
    ]
    return {
        "ic": spearman(scores, returns),
        "quantiles_low_to_high": quantiles,
        "top_minus_bottom": quantiles[-1] - quantiles[0]
        if quantiles[-1] is not None and quantiles[0] is not None
        else None,
        "count": len(rows),
    }


def _rank(rows, weights, cap, top_n):
    def score(row):
        return sum((row["FA_" + cap] if k == "FA" else row[k]) * w for k, w in weights.items())

    return [r["symbol"] for r in sorted(rows, key=lambda r: (-score(r), r["symbol"]))[:top_n]]


def _mean_ic(quality):
    values = [r["ic"] for r in quality if r["ic"] is not None]
    return float(np.mean(values)) if values else None


def choose_cap(periods, quality, signal_day, min_train):
    """Purge unfinished train labels (including the period immediately before test)."""
    train = [p for p in periods if p["next_execution_date"] <= signal_day]
    if len(train) < min_train:
        return None, train, {}
    means = {cap: _mean_ic([quality[cap][p["date"]] for p in train]) for cap in ("on", "off")}
    if all(v is None for v in means.values()):
        return None, train, means
    # Deterministic tie: on. Selection considers completed TRAIN labels only.
    cap = max(
        ("on", "off"),
        key=lambda c: (means[c] if means[c] is not None else float("-inf"), c == "on"),
    )
    return cap, train, means


def evaluate(panel, prices, calendar, config, min_value, control=None, sim_extra=None):
    """Six fixed comparisons plus train-selected OOS strategies; no NEWS ablation."""
    control = control or NullControl()
    rows, excluded = eligible_panel(panel, min_value, config["liquidity_window"])

    def unavailable(reason):
        return {
            "status": "UNAVAILABLE",
            "reason": reason,
            "reasons": [reason],
            "excluded": excluded,
            "metrics": None,
            "equity_curve": [],
            "trades": [],
            "comparisons": {},
            "walk_forward": {},
            "benchmarks": {},
            "limitations": ["Không tạo số liệu khi không đủ mã hợp lệ."],
        }

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["date"]].append(row)
    periods = []
    for day in sorted(grouped):
        group = grouped[day]
        endpoints = {(r["execution_date"], r["next_execution_date"]) for r in group}
        if len(endpoints) != 1:
            raise ValueError("Inconsistent period endpoints")
        if len(group) < config["top_n"]:
            return unavailable("Insufficient eligible members")
        periods.append({k: group[0][k] for k in ("date", "execution_date", "next_execution_date")})
    if not periods:
        return unavailable("No complete forward periods")
    for before, after in zip(periods, periods[1:], strict=False):
        if before["next_execution_date"] != after["execution_date"]:
            raise ValueError("Missing/overlapping forward period; cannot bridge membership gaps")
    split = max(
        config["walk_forward_min_train_periods"] + 1,
        int(len(periods) * (1 - config["out_of_sample_fraction"])),
    )
    test_periods = periods[split:]
    sim_config = {
        "initial_cash": config["initial_cash_vnd"],
        **{
            k: config[k]
            for k in (
                "lot_size",
                "settlement_sessions",
                "buy_fee",
                "sell_fee",
                "sell_tax",
                "slippage",
                "max_volume_participation",
                "annual_sessions",
                "risk_free_annual",
                "execution",
            )
        },
        **(sim_extra or {}),
    }

    def replay(signals, first, last=None):
        stop = last or calendar[-1]
        # Include the signal day's volume; execution is at the following open.
        days = [d for d in calendar if first <= d <= stop]
        bars = [r for r in prices if first <= r["date"] <= stop]
        return simulate(bars, signals, calendar=days, **sim_config)

    comparisons, selected = {}, {}
    for number, (name, weights) in enumerate(config["ablations"].items()):
        control.checkpoint(number, len(config["ablations"]) + 1, "walk_forward:" + name)
        quality = {
            cap: {day: _quality(group, weights, cap) for day, group in grouped.items()}
            for cap in ("on", "off")
        }
        for cap in ("on", "off"):
            signals = {
                day: _rank(group, weights, cap, config["top_n"]) for day, group in grouped.items()
            }
            full = replay(signals, periods[0]["date"])
            oos = (
                replay(
                    {p["date"]: signals[p["date"]] for p in test_periods}, test_periods[0]["date"]
                )
                if test_periods
                else None
            )
            comparisons[name + ":" + cap] = {
                "weights": weights,
                "cap_mode": cap,
                "metrics": full["metrics"],
                "oos_metrics": oos["metrics"] if oos else None,
                "mean_ic": _mean_ic(list(quality[cap].values())),
                "oos_mean_ic": _mean_ic([quality[cap][p["date"]] for p in test_periods]),
                "periods": [{"date": day, **q} for day, q in quality[cap].items()],
            }
        decisions, signals = [], {}
        for p in test_periods:
            cap, train, means = choose_cap(
                periods, quality, p["date"], config["walk_forward_min_train_periods"]
            )
            if cap is None:
                continue
            signals[p["date"]] = _rank(grouped[p["date"]], weights, cap, config["top_n"])
            decisions.append(
                {
                    "date": p["date"],
                    "cap_mode": cap,
                    "train_periods": len(train),
                    "train_label_end": train[-1]["next_execution_date"],
                    "train_mean_ic": means,
                    "selected_symbols": signals[p["date"]],
                    "test_ic": quality[cap][p["date"]]["ic"],
                }
            )
        evaluated = replay(signals, test_periods[0]["date"]) if signals else None
        selected[name] = {
            "status": "COMPLETE" if evaluated else "INSUFFICIENT_TRAIN_PERIODS",
            "decisions": decisions,
            "result": evaluated,
            "mean_ic": _mean_ic([{"ic": d["test_ic"]} for d in decisions]),
        }
    first = test_periods[0]["date"] if test_periods else periods[0]["date"]
    benchmark_periods = test_periods or periods
    equal = replay(
        {p["date"]: sorted(r["symbol"] for r in grouped[p["date"]]) for p in benchmark_periods},
        first,
    )
    control.checkpoint(3, 4, "random_baselines")
    rng = np.random.default_rng(config["seed"])
    random_returns = []
    for i in range(config["random_baseline_runs"]):
        if i % 10 == 0:
            control.checkpoint(3, 4, f"random_baselines:{i}")
        signals = {
            p["date"]: list(
                rng.choice(
                    sorted(r["symbol"] for r in grouped[p["date"]]), config["top_n"], replace=False
                )
            )
            for p in benchmark_periods
        }
        random_returns.append(replay(signals, first)["metrics"]["total_return"])
    primary = selected["FA_TA"]["result"]
    control.checkpoint(4, 4, "backtest_complete")
    return {
        "status": "COMPLETE" if primary else "INSUFFICIENT_TRAIN_PERIODS",
        "reasons": []
        if primary
        else ["Không đủ kỳ train đã kết thúc để chạy test; chỉ có so sánh chẩn đoán."],
        "split": {
            "total_periods": len(periods),
            "test_start": first if test_periods else None,
            "test_periods": len(test_periods),
            "objective": "completed_train_mean_spearman_ic",
            "minimum_train_periods": config["walk_forward_min_train_periods"],
        },
        "comparisons": comparisons,
        "walk_forward": selected,
        "excluded": excluded,
        "benchmarks": {
            "equal_weight_eligible": {
                "label": "Danh mục đều trọng số các mã đủ điều kiện; không phải chỉ số VN30",
                "scope": "OOS" if test_periods else "FULL_DIAGNOSTIC",
                "metrics": equal["metrics"],
                "equity_curve": equal["equity_curve"],
            },
            "random_top_n": {
                "seed": config["seed"],
                "runs": len(random_returns),
                "mean_total_return": float(np.mean(random_returns)),
                "total_returns": random_returns,
            },
            "VN30": {"status": "UNAVAILABLE", "reason": "Không có chuỗi chỉ số đã xác minh"},
            "VNINDEX": {"status": "UNAVAILABLE", "reason": "Không có chuỗi chỉ số đã xác minh"},
        },
        "metrics": primary["metrics"] if primary else None,
        "equity_curve": primary["equity_curve"] if primary else [],
        "trades": primary["trades"] if primary else [],
        "panel_hash": hashlib.sha256(json.dumps(panel, sort_keys=True).encode()).hexdigest(),
        "limitations": [
            "NEWS không được backtest; FA/TA dùng trọng số riêng cố định 56,25%/43,75%.",
            "Các so sánh cố định toàn kỳ là chẩn đoán; không dùng để chọn chế độ cho test.",
            "Chỉ lựa chọn on/off trong train; chưa chốt mặc định scoring thị trường.",
            "IC và phân vị đo open-to-open; NAV mô phỏng đánh dấu close theo phiên.",
        ],
    }
