"""Illustrative point-in-time backtest on the cached source data (spec section 9.1).

The strict engine (``engine.run_backtest``) refuses to run without verified price
adjustments, publication vintages and historical VN30 membership, which the free
source does not provide. This mode runs anyway with the conservative fallbacks the
assignment allows and reports every resulting bias explicitly:

* Financial statements become known ``quarter_publication_lag_days`` (45) after a
  quarter end and ``annual_publication_lag_days`` (90) after a year end.
* Universe = today's VN30 selection for every date (survivorship bias).
* Prices are the source's adjusted daily bars; the trading calendar is the set of
  dates that have bars.
* Only ``S_ex_news`` is computed: no historical news archive with trusted
  timestamps exists, so ``S_full`` is reported as unavailable, never fabricated.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import UTC, date, datetime, timedelta
from statistics import mean, pstdev
from uuid import uuid4

import pandas as pd

MODE = "illustrative"


def _spearman(scores: list[float], returns: list[float]) -> float | None:
    """Spearman rank correlation with average ranks for ties."""
    if len(scores) < 3:
        return None
    a = pd.Series(scores).rank()
    b = pd.Series(returns).rank()
    if a.std() == 0 or b.std() == 0:
        return None
    return float(a.corr(b))


def _load(symbols: list[str], source: str, first: date, last: date):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from backend.app.db.models import FundamentalValue, PriceBar
    from backend.app.db.session import initialize_database

    engine = initialize_database()
    with Session(engine) as session:
        bars = session.execute(
            select(
                PriceBar.id,
                PriceBar.symbol,
                PriceBar.as_of_date,
                PriceBar.open,
                PriceBar.high,
                PriceBar.low,
                PriceBar.close,
                PriceBar.volume,
                PriceBar.fetched_at,
            ).where(
                PriceBar.symbol.in_(symbols),
                PriceBar.source == source,
                PriceBar.as_of_date >= first,
                PriceBar.as_of_date <= last,
            )
        ).all()
        facts = session.execute(
            select(
                FundamentalValue.id,
                FundamentalValue.symbol,
                FundamentalValue.metric,
                FundamentalValue.period_end,
                FundamentalValue.period_type,
                FundamentalValue.value,
                FundamentalValue.unit,
                FundamentalValue.fetched_at,
                FundamentalValue.available_at,
            ).where(
                FundamentalValue.symbol.in_(symbols),
                FundamentalValue.source == source,
                FundamentalValue.period_end <= last,
            )
        ).all()
    prices = pd.DataFrame(bars, columns=[c for c in bars[0]._fields] if bars else [])
    if not prices.empty:
        # Intraday and final bars of one session can both exist: keep the latest fetch.
        prices = (
            prices.sort_values("fetched_at")
            .drop_duplicates(["symbol", "as_of_date"], keep="last")
            .sort_values(["symbol", "as_of_date"])
        )
        for column in ("open", "high", "low", "close", "volume"):
            prices[column] = prices[column].astype(float)
    fundamentals = pd.DataFrame(facts, columns=[c for c in facts[0]._fields] if facts else [])
    if not fundamentals.empty:
        fundamentals["value"] = fundamentals["value"].map(
            lambda v: float(v) if v is not None else None
        )
    return prices, fundamentals


def _signal_days(sessions: list[date], rebalance: str) -> list[date]:
    """Last available session of each month/quarter; the first session starts the run."""

    def bucket(day: date) -> tuple[int, int]:
        return day.year, day.month if rebalance == "monthly" else (day.month - 1) // 3

    days = [sessions[0]]
    days += [
        day
        for day, following in zip(sessions, sessions[1:], strict=False)
        if bucket(day) != bucket(following) and day != sessions[0]
    ]
    return days


def _score_at(symbol, sector, day, prices, fundamentals, settings, weights):
    """Score one symbol using only data known at the close of ``day``."""
    from backend.app.analysis.fa import score_fa
    from backend.app.analysis.service import _statements
    from backend.app.analysis.ta import score_ta

    requirements = settings.data_requirements
    px = prices.loc[prices.as_of_date <= day]
    if len(px) < requirements["min_price_sessions"]:
        return None, f"thiếu phiên giá ({len(px)}/{requirements['min_price_sessions']})"
    ta = score_ta(px.rename(columns={"as_of_date": "time"}), settings.scoring)
    if ta.score is None:
        return None, "TA không đủ chỉ báo"
    known = fundamentals.loc[fundamentals.known_at <= day]
    quarters = known.loc[known.period_type.eq("quarter"), "period_end"]
    if quarters.nunique() < requirements["min_quarters"]:
        return None, "thiếu số quý BCTC đã công bố (theo độ trễ)"
    if (day - quarters.max()).days > requirements["fundamental_stale_days"]:
        return None, "BCTC đã công bố quá cũ"
    statements = _statements(known)
    fa = score_fa(
        statements["income"],
        statements["balance"],
        statements["cashflow"],
        statements["ratio"],
        sector,
        settings.sector_metrics,
        requirements,
        day,
    )
    if fa.score is None:
        return None, "FA thiếu chỉ tiêu ngành"
    components = {"FA": fa.score, "TA": ta.score}
    score = sum(components[name] * weight for name, weight in weights.items())
    return dict(symbol=symbol, score=round(score, 4), components=components), None


def run_illustrative_backtest(request: dict, settings) -> dict:
    """Replay monthly/quarterly rankings with lagged financials and simulate trades."""
    from backend.app.backtest.engine import simulate
    from backend.app.db.models import BacktestRun
    from backend.app.db.session import initialize_database

    config = dict(settings.backtest)
    requested_mode = request.get("score_mode") or "S_ex_news"
    for key in ("top_n", "rebalance", "buy_fee", "sell_fee", "sell_tax", "slippage"):
        if request.get(key) is not None:
            config[key] = request[key]
    start = date.fromisoformat(str(request["start_date"]))
    end = date.fromisoformat(str(request["end_date"]))
    if start >= end:
        raise ValueError("start_date must precede end_date")
    sectors = {s.symbol: s.sector for s in settings.universe.selected}
    symbols = list(dict.fromkeys(request.get("symbols") or list(sectors)))
    if not 1 <= config["top_n"] <= len(symbols):
        raise ValueError("top_n exceeds selected universe")
    source = settings.sources.get("provider_source", "VCI")
    source = source if source.startswith("vnstock/") else "vnstock/" + source.upper()
    multiplier = float(settings.sources.get("price_unit_multiplier", 1))
    lags = {
        "quarter": settings.data_requirements["quarter_publication_lag_days"],
        "year": settings.data_requirements["annual_publication_lag_days"],
    }
    weights = config["modes"]["S_ex_news"]
    limitations = [
        "CHẾ ĐỘ MINH HỌA — không phải backtest point-in-time nghiêm ngặt.",
        "Survivorship bias: dùng thành phần VN30 hiện tại cho mọi thời điểm trong quá khứ.",
        f"BCTC được coi là công bố sau {lags['quarter']} ngày (quý) / {lags['year']} ngày "
        "(năm) kể từ cuối kỳ; số liệu là bản tải hôm nay nên có thể chứa điều chỉnh hồi tố.",
        "Giá là chuỗi đã điều chỉnh của nguồn, chưa đối chiếu sự kiện doanh nghiệp; lịch "
        "phiên lấy từ các ngày có dữ liệu; không áp biên độ giá.",
        "Chế độ điểm S_ex_news (FA 56,25% + TA 43,75%) — KHÔNG phải công thức chuẩn 45/35/20.",
    ]
    if requested_mode == "S_full":
        limitations.append(
            "S_full không khả dụng: không có kho tin lịch sử có timestamp tin cậy; "
            "hệ thống không tạo tin quá khứ nên chạy S_ex_news."
        )

    lookback = start - timedelta(days=int(settings.data_requirements["min_price_sessions"] * 1.6))
    prices, fundamentals = _load(symbols, source, lookback, end)
    if prices.empty:
        raise ValueError("Chưa có dữ liệu giá; hãy cập nhật dữ liệu trước.")
    if not fundamentals.empty:
        fundamentals["known_at"] = fundamentals.apply(
            lambda r: r.period_end + timedelta(days=lags.get(r.period_type, lags["year"])), axis=1
        )
    sessions = sorted(d for d in prices.as_of_date.unique() if start <= d <= end)
    if len(sessions) < 2:
        raise ValueError("Không có phiên giao dịch trong khoảng thời gian đã chọn.")
    by_symbol_prices = {s: g for s, g in prices.groupby("symbol")}
    by_symbol_facts = {s: g for s, g in fundamentals.groupby("symbol")} if len(fundamentals) else {}

    replay, signals, exclusions = [], {}, {}
    signal_days = _signal_days(sessions, config["rebalance"])
    for day in signal_days:
        scored = []
        for symbol in symbols:
            sector = sectors.get(symbol)
            if sector not in settings.sector_metrics["sector_sets"]:
                exclusions.setdefault(symbol, set()).add("không có cấu hình ngành")
                continue
            row, reason = _score_at(
                symbol,
                sector,
                day,
                by_symbol_prices.get(symbol, prices.iloc[0:0]),
                by_symbol_facts.get(symbol, fundamentals.iloc[0:0]),
                settings,
                weights,
            )
            if reason:
                exclusions.setdefault(symbol, set()).add(reason)
            else:
                scored.append(row)
        ranked = sorted(scored, key=lambda r: (-r["score"], r["symbol"]))
        if len(ranked) >= config["top_n"]:
            signals[day.isoformat()] = [r["symbol"] for r in ranked[: config["top_n"]]]
        replay.append(dict(date=day.isoformat(), eligible=len(ranked), ranking=ranked))

    usable = [p for p in replay if len(p["ranking"]) >= config["top_n"]]
    if not usable:
        return _persist(
            dict(
                status="UNAVAILABLE",
                mode=MODE,
                score_mode="S_ex_news",
                start_date=str(start),
                end_date=str(end),
                reasons=[
                    f"Không kỳ nào có đủ {config['top_n']} mã chấm được điểm. "
                    "Hãy chọn khoảng thời gian gần hơn hoặc cập nhật thêm lịch sử."
                ]
                + [f"{s}: {'; '.join(sorted(r))}" for s, r in sorted(exclusions.items())],
                limitations=limitations,
                signal_replay=replay,
                metrics=None,
                equity_curve=[],
                trades=[],
            ),
            settings,
            config,
            request,
            symbols,
            BacktestRun,
            initialize_database,
        )

    in_range = prices.loc[prices.as_of_date.isin(set(sessions))]
    raw = [
        dict(
            date=r.as_of_date.isoformat(),
            symbol=r.symbol,
            open=r.open * multiplier,
            close=r.close * multiplier,
            volume=r.volume,
        )
        for r in in_range.itertuples()
    ]
    calendar = [d.isoformat() for d in sessions]
    sim_config = dict(
        initial_cash=config["initial_cash_vnd"],
        lot_size=config["lot_size"],
        settlement_sessions=config["settlement_sessions"],
        buy_fee=config["buy_fee"],
        sell_fee=config["sell_fee"],
        sell_tax=config["sell_tax"],
        slippage=config["slippage"],
        max_volume_participation=config["max_volume_participation"],
        annual_sessions=config["annual_sessions"],
        risk_free_annual=config["risk_free_annual"],
        execution=config["execution"],
        calendar=calendar,
    )
    simulated = simulate(raw, signals, **sim_config)
    limitations.extend(simulated["limitations"])

    # Signal quality: Spearman IC and tertiles of next-period returns.
    closes = {s: dict(zip(g.as_of_date, g.close, strict=True)) for s, g in by_symbol_prices.items()}
    ics, tertiles = [], {"top": [], "middle": [], "bottom": []}
    for current, following in zip(usable, usable[1:], strict=False):
        t0, t1 = date.fromisoformat(current["date"]), date.fromisoformat(following["date"])
        pairs = []
        for row in current["ranking"]:
            a, b = closes.get(row["symbol"], {}).get(t0), closes.get(row["symbol"], {}).get(t1)
            if a and b:
                pairs.append((row["score"], b / a - 1))
        ic = _spearman([p[0] for p in pairs], [p[1] for p in pairs])
        if ic is not None:
            ics.append(ic)
        if len(pairs) >= 3:
            ordered = sorted(pairs, key=lambda p: -p[0])
            third = len(ordered) / 3
            groups = {
                "top": ordered[: math.ceil(third)],
                "middle": ordered[math.ceil(third) : math.ceil(2 * third)],
                "bottom": ordered[math.ceil(2 * third) :],
            }
            for name, members in groups.items():
                if members:
                    tertiles[name].append(mean(r for _, r in members))
    ic_mean = mean(ics) if ics else None
    ic_t = (
        ic_mean / (pstdev(ics) / math.sqrt(len(ics))) if len(ics) > 2 and pstdev(ics) > 0 else None
    )
    signal_quality = dict(
        ic_mean=ic_mean,
        ic_t_stat=ic_t,
        ic_periods=len(ics),
        ic_positive_share=sum(ic > 0 for ic in ics) / len(ics) if ics else None,
        tertile_mean_period_return={k: (mean(v) if v else None) for k, v in tertiles.items()},
    )

    benchmarks = {}
    first_members = [s for s in symbols if closes.get(s, {}).get(sessions[0])]
    if first_members:
        baseline = simulate(raw, {calendar[0]: first_members}, **sim_config)
        benchmarks["equal_weight_buy_hold"] = dict(
            status="COMPLETE",
            label=f"Mua và giữ đều {len(first_members)} mã",
            metrics=baseline["metrics"],
            equity_curve=baseline["equity_curve"],
        )
    rng, random_returns = random.Random(config["seed"]), []
    for _ in range(config["random_baseline_runs"]):
        random_signals = {
            p["date"]: rng.sample([r["symbol"] for r in p["ranking"]], config["top_n"])
            for p in usable
        }
        random_returns.append(
            simulate(raw, random_signals, **sim_config)["metrics"]["total_return"]
        )
    ordered = sorted(random_returns)
    strategy_return = simulated["metrics"]["total_return"]
    benchmarks["random_top_n"] = dict(
        status="COMPLETE",
        label=f"Chọn ngẫu nhiên {config['top_n']} mã ({len(ordered)} lần, seed {config['seed']})",
        runs=len(ordered),
        mean_total_return=mean(ordered),
        p05_total_return=ordered[int(0.05 * (len(ordered) - 1))],
        p95_total_return=ordered[int(0.95 * (len(ordered) - 1))],
        strategy_percentile=sum(r <= strategy_return for r in ordered) / len(ordered),
    )
    for name in ("VN30", "VNINDEX"):
        benchmarks[name] = dict(status="UNAVAILABLE", reason="Chưa lưu chuỗi giá chỉ số")
    if "equal_weight_buy_hold" in benchmarks:
        simulated["metrics"]["excess_return_vs_equal_weight"] = (
            strategy_return - benchmarks["equal_weight_buy_hold"]["metrics"]["total_return"]
        )
    simulated["metrics"]["total_fees_vnd"] = sum(t["fees"] for t in simulated["trades"])
    simulated["metrics"]["rebalance_periods"] = len(usable)

    if len(symbols) < config["small_universe_warning_below"]:
        limitations.append(f"Chỉ {len(symbols)} mã (< 10): kết quả mang tính minh họa.")
    if len(usable) < config["minimum_periods_for_inference"]:
        limitations.append(
            f"Chỉ {len(usable)} kỳ tái cân bằng (< {config['minimum_periods_for_inference']}): "
            "chưa đủ để kết luận thống kê."
        )
    if ic_t is None or abs(ic_t) < 2:
        limitations.append(
            "IC chưa có ý nghĩa thống kê (|t| < 2): không kết luận điểm S phân biệt được "
            "cổ phiếu tốt/kém."
        )
    result = dict(
        status="COMPLETE",
        mode=MODE,
        score_mode="S_ex_news",
        weights=weights,
        start_date=str(start),
        end_date=str(end),
        reasons=[f"{s}: {'; '.join(sorted(r))}" for s, r in sorted(exclusions.items())],
        metrics=simulated["metrics"],
        equity_curve=simulated["equity_curve"],
        drawdown_curve=[
            dict(date=r["date"], drawdown=r["drawdown"]) for r in simulated["equity_curve"]
        ],
        trades=simulated["trades"],
        benchmarks=benchmarks,
        signal_quality=signal_quality,
        signal_replay=replay,
        limitations=limitations,
    )
    return _persist(
        result, settings, config, request, symbols, BacktestRun, initialize_database, prices
    )


def _persist(result, settings, config, request, symbols, model, init_db, prices=None):
    """Store the run with config/data hashes and the seed so it can be reproduced."""
    from sqlalchemy.orm import Session

    snapshot = dict(
        settings=settings.model_dump(mode="json"),
        effective_backtest=config,
        request={**request, "symbols": symbols},
    )
    result["config_hash"] = hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()
    result["data_hash"] = hashlib.sha256(
        (prices.id.sort_values().to_json() if prices is not None else "").encode()
    ).hexdigest()
    result["seed"] = config["seed"]
    run_id = str(uuid4())
    result["backtest_run_id"] = run_id
    with Session(init_db()) as session:
        session.add(
            model(
                id=run_id,
                created_at=datetime.now(UTC),
                mode=MODE,
                seed=config["seed"],
                config_hash=result["config_hash"],
                data_hash=result["data_hash"],
                config_snapshot=snapshot,
                input_record_ids={"price_bar_count": 0 if prices is None else len(prices)},
                results=json.loads(json.dumps(result, default=str)),
                limitations=result["limitations"],
            )
        )
        session.commit()
    return result
