"""Stage 2 scoring rules: static sector sets, no silent zero, NO_NEWS, PIT, VCI-only, hashes.

Every number here is a SYNTHETIC fixture; tickers TAA/TAB/... are not real symbols.
"""

import hashlib
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.app.analysis.fa import (
    FAResult,
    IndicatorInput,
    compute_fa_inputs,
    extract_metric_from_financials,
    score_fa_group,
)
from backend.app.analysis.news import NewsResult
from backend.app.analysis.scoring import (
    compute_composite_score,
    rank_stocks,
    score_news_component,
    weight_sensitivity,
)
from backend.app.analysis.ta import TAResult, score_ta, window_gaps
from backend.app.core.config import load_settings, sector_rules

SETTINGS = load_settings()
METRICS = SETTINGS.sector_metrics


def _inputs(sector, value=1.0, history=12, skip=()):
    rules = sector_rules(METRICS, sector)
    return {
        m: IndicatorInput(
            m,
            None if m in skip else value,
            "SYNTHETIC missing" if m in skip else None,
            "2026-Q2",
            tuple([value] * history),
        )
        for m in rules
    }


# --- B: static sets, percentile vs small-group rule, never zero, never reweighted ----------


def test_banking_indicator_is_percentile_inside_the_sector():
    banks = [f"TB{i}" for i in range(6)]
    inputs = {s: _inputs("banking") for s in banks}
    for i, s in enumerate(banks):  # ROE 0.10 ... 0.15, NPL (lower is better) 0.01 ... 0.06
        inputs[s]["roe"] = IndicatorInput("roe", 0.10 + i / 100, None, "2026-Q2")
        inputs[s]["npl"] = IndicatorInput("npl", 0.01 + i / 100, None, "2026-Q2")
    result = score_fa_group(inputs, dict.fromkeys(banks, "banking"), METRICS, date(2026, 10, 10))
    roe = [result[s].breakdown["roe"]["score"] for s in banks]
    npl = [result[s].breakdown["npl"]["score"] for s in banks]
    assert roe == [0.0, 20.0, 40.0, 60.0, 80.0, 100.0]
    assert npl == [100.0, 80.0, 60.0, 40.0, 20.0, 0.0]
    assert result["TB0"].breakdown["roe"]["mode"] == "sector_percentile"
    assert result["TB0"].breakdown["roe"]["peers"] == 6
    assert "LOW_CONFIDENCE" not in result["TB0"].breakdown["_summary"]["flags"]


def test_small_group_blends_absolute_and_own_history_and_flags_low_confidence():
    inputs = _inputs("securities", history=12)
    # ROE rule: lower 0.03, upper 0.20 -> 0.115 is absolute 50; beats 9 of 12 history values.
    history = (0.05,) * 9 + (0.115,) * 2 + (0.30,)
    inputs["roe"] = IndicatorInput("roe", 0.115, None, "2026-Q2", history)
    result = score_fa_group({"TSA": inputs}, {"TSA": "securities"}, METRICS)["TSA"]
    roe = result.breakdown["roe"]
    assert roe["mode"] == "absolute+own_history"
    assert roe["absolute_score"] == 50.0
    assert roe["own_history_score"] == round(100 * (9 + 0.5 * 2) / 12, 4)
    assert roe["score"] == round(0.5 * 50 + 0.5 * 100 * 10 / 12, 4)
    assert "LOW_CONFIDENCE" in result.breakdown["_summary"]["flags"]


def test_short_own_history_makes_indicator_missing_not_absolute_only():
    inputs = _inputs("securities", history=12)
    inputs["pb"] = IndicatorInput("pb", 1.2, None, "2026-Q2", (1.0,) * 11)
    result = score_fa_group({"TSA": inputs}, {"TSA": "securities"}, METRICS)["TSA"]
    assert result.score is None and result.status == "PARTIAL_ANALYSIS"
    assert result.breakdown["pb"]["reason"].startswith("HISTORY_SHORT: 11/12")


@pytest.mark.parametrize("sector", sorted(METRICS["sector_sets"]))
def test_missing_any_indicator_never_scores_zero_and_never_reweights(sector):
    full = score_fa_group({"T": _inputs(sector)}, {"T": sector}, METRICS)["T"]
    assert full.status == "COMPLETE" and full.score is not None
    for metric in sector_rules(METRICS, sector):
        partial = score_fa_group({"T": _inputs(sector, skip={metric})}, {"T": sector}, METRICS)
        fa = partial["T"]
        assert fa.score is None, metric  # never a silent 0 and never a reweighted total
        assert fa.status == "PARTIAL_ANALYSIS"
        assert fa.breakdown[metric]["score"] is None
        assert fa.breakdown["_summary"]["missing"] == [metric]
        composite = compute_composite_score(
            "T",
            sector,
            fa,
            TAResult(60.0, "COMPLETE", [], {}),
            NewsResult(50.0, "COMPLETE", [], {}),
            SETTINGS.scoring["weights"],
        )
        assert composite.total_score is None and composite.status == "PARTIAL_ANALYSIS"
        main, secondary = rank_stocks([composite])
        assert main == [] and secondary[0].symbol == "T"


def test_out_of_plausible_range_is_excluded_with_reason():
    ratio = pd.DataFrame(
        [{"item": "ROE (%)", "item_en": "ROE (%)", "unit": "ratio", "2026-Q2": 5.0}]
    )  # 500% ROE: a source/unit error, not a great bank
    statements = {"income": None, "balance": None, "cashflow": None, "ratio": ratio}
    out = compute_fa_inputs(statements, "banking", METRICS, None, date(2026, 10, 10))
    assert out["roe"].value is None
    assert out["roe"].reason.startswith("OUT_OF_PLAUSIBLE_RANGE")


def test_own_history_uses_only_quarters_before_each_cut():
    """Look-ahead guard: the value 'at' a past quarter never sees a later column."""
    quarters = [f"{y}-Q{q}" for y in range(2020, 2026) for q in range(1, 5)]  # 24 quarters
    ratio = pd.DataFrame(
        [
            {
                "item": "ROE (%)",
                "item_en": "ROE (%)",
                "unit": "ratio",
                **{p: round(0.01 * (i + 1), 2) for i, p in enumerate(quarters)},
            }
        ]
    )
    statements = {"income": None, "balance": None, "cashflow": None, "ratio": ratio}
    out = compute_fa_inputs(statements, "securities", METRICS, None, None)["roe"]
    assert out.value == 0.24 and out.period == "2025-Q4"
    assert out.history == tuple(round(0.01 * k, 2) for k in range(23, 3, -1))  # 0.23 ... 0.04


def test_every_indicator_breakdown_carries_value_score_source_period_as_of():
    result = score_fa_group({"T": _inputs("steel")}, {"T": "steel"}, METRICS, date(2026, 10, 10))[
        "T"
    ]
    for metric in sector_rules(METRICS, "steel"):
        entry = result.breakdown[metric]
        assert {"value", "score", "source", "period", "as_of", "formula", "inputs"} <= set(entry)
        assert entry["as_of"] == "2026-10-10" and entry["period"] == "2026-Q2"


def test_securities_set_excludes_cir_with_documented_reason():
    assert "cir" not in sector_rules(METRICS, "securities")
    assert "cir" in METRICS["sets"]["securities"]["excluded"]
    assert set(METRICS["generic_sectors"]) == {"real_estate", "oil_gas", "general"}


# --- valuation from the close on/before as_of (VCI multiples use the fetch-day price) -------


def _valuation_tables():
    ratio = pd.DataFrame(
        [
            {
                "item": "Outstanding Shares (mil)",
                "item_en": "Outstanding Shares (mil)",
                "unit": "shares",
                "2026-Q2": 1_000_000.0,
            }
        ]
    )
    quarters = ["2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]
    income = pd.DataFrame(
        [
            {
                "item": "Lợi nhuận của Cổ đông của Công ty mẹ",
                "unit": "VND",
                **dict.fromkeys(quarters, 500_000_000.0),
            }
        ]
    )
    balance = pd.DataFrame(
        [
            {"item": "Vốn chủ sở hữu", "unit": "VND", "2026-Q2": 10_500_000_000.0},
            {"item": "Lợi ích cổ đông không kiểm soát", "unit": "VND", "2026-Q2": 500_000_000.0},
            {"item": "Lợi ích của cổ đông thiểu số", "unit": "VND", "2026-Q2": 0.0},
        ]
    )
    return ratio, income, balance


def test_pe_and_pb_use_point_in_time_price_and_parent_equity():
    ratio, income, balance = _valuation_tables()
    args = (income, balance, None, ratio)
    # Price 20,000 VND on as_of: cap 20bn; TTM parent profit 2bn; parent equity 10bn.
    pe = extract_metric_from_financials(*args, "pe", "retail", None, None, price_vnd=20_000.0)
    pb = extract_metric_from_financials(*args, "pb", "general", None, None, price_vnd=20_000.0)
    assert pe == (10.0, None)
    assert pb == (2.0, None)  # pre-2015 minority label (0.0) is not mixed with the current one
    missing = extract_metric_from_financials(*args, "pe", "retail", None, None, price_vnd=None)
    assert missing[0] is None and "close" in missing[1]


# --- NEWS: NO_NEWS (checked, empty) vs missing/failed/stale source -------------------------


def _check(days_ago, status="NO_NEWS"):
    fetched = datetime(2026, 10, 10, tzinfo=UTC) - timedelta(days=days_ago)
    return SimpleNamespace(fetched_at=fetched, unit_metadata={"status": status})


def test_no_news_is_neutral_50_and_distinct_from_source_failure():
    cutoff = datetime(2026, 10, 10, 16, tzinfo=UTC)
    config = SETTINGS.scoring
    no_news = score_news_component(pd.DataFrame(), _check(0), config, cutoff)
    assert (no_news.score, no_news.status, no_news.breakdown["flags"]) == (
        50.0,
        "COMPLETE",
        ["NO_NEWS"],
    )
    never = score_news_component(pd.DataFrame(), None, config, cutoff)
    assert never.score is None and never.status == "INSUFFICIENT_DATA"
    stale = score_news_component(pd.DataFrame(), _check(30), config, cutoff)
    assert stale.score is None and stale.status == "INSUFFICIENT_DATA"
    unrelated = pd.DataFrame(
        [{"title": "Thời tiết hôm nay", "published_at": cutoff - timedelta(days=1), "url": "x"}]
    )
    irrelevant = score_news_component(unrelated, _check(0, "OK"), config, cutoff)
    assert irrelevant.score == 50.0 and irrelevant.breakdown["flags"] == ["NO_RELEVANT_NEWS"]


def test_no_news_stock_enters_main_ranking_with_flag_and_full_completeness():
    fa = FAResult(70.0, "COMPLETE", [], {"_summary": {"flags": []}})
    ta = TAResult(60.0, "COMPLETE", [], {"_summary": {"flags": []}})
    news = NewsResult(50.0, "COMPLETE", [], {"flags": ["NO_NEWS"]})
    composite = compute_composite_score("T", "retail", fa, ta, news, SETTINGS.scoring["weights"])
    assert composite.total_score == round(0.45 * 70 + 0.35 * 60 + 0.20 * 50, 4)
    assert composite.data_completeness == 100.0
    assert "NO_NEWS" in composite.flags
    main, _ = rank_stocks([composite], SETTINGS.scoring["percentile_tiers"])
    assert main[0].symbol == "T"


def test_data_completeness_counts_covered_sub_weights():
    fa = FAResult(None, "PARTIAL_ANALYSIS", ["x"], {"_summary": {"total_weight_covered": 0.8}})
    ta = TAResult(55.0, "COMPLETE", [], {})
    news = NewsResult(None, "INSUFFICIENT_DATA", ["x"], {})
    composite = compute_composite_score("T", "steel", fa, ta, news, SETTINGS.scoring["weights"])
    assert composite.data_completeness == round(100 * (0.45 * 0.8 + 0.35 * 1.0), 2)
    assert composite.total_score is None


# --- ranking language and weight sensitivity ------------------------------------------------


def _composite(symbol, fa, ta, news):
    return compute_composite_score(
        symbol,
        "banking",
        FAResult(fa, "COMPLETE", [], {}),
        TAResult(ta, "COMPLETE", [], {}),
        NewsResult(news, "COMPLETE", [], {}),
        SETTINGS.scoring["weights"],
    )


def test_percentile_tiers_come_from_realised_ranks_not_fixed_thresholds():
    scores = [_composite(f"T{i}", 10 + i, 10 + i, 10 + i) for i in range(5)]  # all low S
    main, _ = rank_stocks(scores, SETTINGS.scoring["percentile_tiers"])
    assert [r.percentile for r in main] == [100.0, 75.0, 50.0, 25.0, 0.0]
    assert main[0].tier == "Nhóm 20% điểm cao nhất"  # even though its S is only 14
    assert main[-1].tier == "Nhóm 20% điểm thấp nhất"


def test_weight_sensitivity_reports_rank_stability():
    scores = [
        _composite("FA_STRONG", 90, 10, 50),
        _composite("TA_STRONG", 10, 95, 50),
        _composite("MIDDLE", 50, 50, 50),
    ]
    out = weight_sensitivity(scores, SETTINGS.scoring["sensitivity_weights"], "base_45_35_20")
    assert out["sets"]["base_45_35_20"]["spearman_vs_base"] == 1.0
    assert out["sets"]["fa_50_30_20"]["top5_overlap"] == 3
    assert out["per_stock"]["FA_STRONG"]["ranks"]["fa_50_30_20"] == 1
    assert out["per_stock"]["TA_STRONG"]["ranks"]["ta_40_40_20"] == 1


# --- TA: own sessions only, gap rule, minimum history ----------------------------------------


def _sessions(n, end=date(2026, 9, 30)):
    days, day = [], end
    while len(days) < n:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return sorted(days)


def _bars(days):
    return pd.DataFrame(
        {
            "time": days,
            "open": [10 + i * 0.01 for i in range(len(days))],
            "high": [10.2 + i * 0.01 for i in range(len(days))],
            "low": [9.8 + i * 0.01 for i in range(len(days))],
            "close": [10 + i * 0.01 for i in range(len(days))],
            "volume": [1_000_000 + (i % 7) * 10_000 for i in range(len(days))],
        }
    )


def test_ta_gap_inside_window_is_flagged_and_large_gap_disables_indicator():
    market = _sessions(260)
    small_gap = [d for i, d in enumerate(market) if not 100 <= i < 105]  # 5 missing (BSR/MCH)
    result = score_ta(_bars(small_gap), SETTINGS.scoring, calendar=market)
    assert result.breakdown["price_ma200"]["gap_sessions"] == 5
    assert result.breakdown["price_ma200"]["score"] is not None  # 5/200 <= 10%
    assert "TA_GAP_IN_WINDOW:price_ma200:5" in result.breakdown["_summary"]["flags"]
    big_gap = [d for i, d in enumerate(market) if not 150 <= i < 180]  # 30 inside window
    result = score_ta(_bars(big_gap), SETTINGS.scoring, calendar=market)
    assert result.breakdown["price_ma200"]["score"] is None
    assert result.score is None and result.status == "PARTIAL_ANALYSIS"
    assert window_gaps(market[:10], market, 10) == 0


def test_ta_indicator_needs_its_minimum_sessions():
    days = _sessions(120)
    result = score_ta(_bars(days), SETTINGS.scoring, calendar=days)
    assert result.breakdown["price_ma200"]["reason"] == "Need 200 sessions, have 120"
    assert result.breakdown["ma20_ma50"]["score"] is not None
    assert result.score is None and result.status == "PARTIAL_ANALYSIS"


def test_liquidity_is_reported_and_flagged_not_scored():
    days = _sessions(260)
    result = score_ta(_bars(days), SETTINGS.scoring, calendar=days, min_traded_value_vnd=1e12)
    summary = result.breakdown["_summary"]
    assert summary["liquidity_vnd"] > 0
    assert "LOW_LIQUIDITY" in summary["flags"]
    assert "liquidity" not in SETTINGS.scoring["ta"]["metrics"]


# --- integration: point-in-time financials, VCI-only reads, reproducible hashes -------------


def _batch(records, fetched, source="VCI", tag="x"):
    from backend.app.data.contracts import Provenance, ProviderBatch

    digest = hashlib.sha256(f"{source}:{tag}".encode()).hexdigest()
    return ProviderBatch(
        records, Provenance(f"vnstock/{source}", "SYNTHETIC", fetched, fetched.date(), digest)
    )


def _seed(engine, monkeypatch):
    """TAA (technology): VCI data plus a conflicting KBS copy. Q2 ROE published 2026-08-14."""
    from backend.app.data import store

    monkeypatch.setattr(store, "engine", engine)
    for day in _sessions(260, end=date(2026, 8, 31)):
        bar = {
            "time": day.isoformat(),
            "open": 20,
            "high": 21,
            "low": 19,
            "close": 20,
            "volume": 10**6,
        }
        known = datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=9)
        store.save_prices("TAA", _batch([bar], known, tag=bar["time"]))
        # KBS is fetched later, so without the source filter it would win "latest vintage".
        kbs = {**bar, "close": 99, "high": 99}
        store.save_prices("TAA", _batch([kbs], known + timedelta(hours=1), "KBS", bar["time"]))
    roe = {"item": "ROE (%)", "item_en": "ROE (%)", "unit": "ratio", "statement": "ratio"}
    q1 = {"2025-Q2": 0.08, "2025-Q3": 0.09, "2025-Q4": 0.095, "2026-Q1": 0.10}
    store.save_fundamentals(
        "TAA", _batch([{**roe, **q1}], datetime(2026, 5, 15, tzinfo=UTC), tag="q1")
    )
    store.save_fundamentals(
        "TAA",
        _batch([{**roe, **q1, "2026-Q2": 0.20}], datetime(2026, 8, 14, tzinfo=UTC), tag="q2"),
    )
    store.save_fundamentals(
        "TAA", _batch([{**roe, "2026-Q1": 0.90}], datetime(2026, 5, 20, tzinfo=UTC), "KBS", "k")
    )


def _roe_only_settings():
    settings = load_settings().model_copy(deep=True)
    settings.sector_metrics["sets"]["roe_only"] = {
        "metrics": {
            "roe": dict(
                weight=1, lower=0, upper=0.4, direction="higher", unit="ratio", own_history=False
            )
        }
    }
    settings.sector_metrics["sector_sets"]["technology"] = "roe_only"
    return settings


def test_financials_published_after_as_of_are_excluded(tmp_path, monkeypatch):
    """C1: Q2 published 2026-08-14 must not be used on 2026-07-31; Q1 is used instead."""
    from backend.app.analysis import service
    from backend.app.db.session import initialize_database

    _seed(initialize_database(tmp_path / "pit.sqlite3"), monkeypatch)
    settings = _roe_only_settings()
    selection = [{"symbol": "TAA", "sector": "technology"}]
    before = service.analyze_cached(selection, date(2026, 7, 31), settings)["stocks"][0]
    roe = before["breakdown"]["FA"]["detail"]["roe"]
    assert (roe["value"], roe["period"]) == (0.10, "2026-Q1")
    after = service.analyze_cached(selection, date(2026, 8, 20), settings)["stocks"][0]
    roe = after["breakdown"]["FA"]["detail"]["roe"]
    assert (roe["value"], roe["period"]) == (0.20, "2026-Q2")


def test_scoring_and_backtest_read_only_the_configured_vci_source(tmp_path, monkeypatch):
    """A4: KBS leftovers (other prices/ROE) never enter scoring or the backtest loader."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from backend.app.analysis import service
    from backend.app.backtest import illustrative
    from backend.app.db import session as database
    from backend.app.db.models import FundamentalValue, PriceBar

    engine = database.initialize_database(tmp_path / "src.sqlite3")
    _seed(engine, monkeypatch)
    with Session(engine) as s:
        kbs_prices = set(s.scalars(select(PriceBar.id).where(PriceBar.source == "vnstock/KBS")))
        kbs_facts = set(
            s.scalars(select(FundamentalValue.id).where(FundamentalValue.source == "vnstock/KBS"))
        )
    assert kbs_prices and kbs_facts
    result = service.analyze_cached(
        [{"symbol": "TAA", "sector": "technology"}], date(2026, 7, 31), _roe_only_settings()
    )["stocks"][0]
    assert result["breakdown"]["FA"]["detail"]["roe"]["value"] == 0.10  # KBS says 0.90
    assert not set(result["provenance"]["price_ids"]) & kbs_prices
    assert not set(result["provenance"]["fundamental_ids"]) & kbs_facts
    assert result["last_price"]["close"] == 20.0  # KBS close is 99
    chart = service.price_series("TAA", date(2025, 1, 1), date(2026, 7, 31), _roe_only_settings())
    assert {bar["close"] for bar in chart["bars"]} == {20.0}

    monkeypatch.setattr(database, "initialize_database", lambda *a, **k: engine)
    prices, facts = illustrative._load(["TAA"], "vnstock/VCI", date(2025, 1, 1), date(2026, 9, 30))
    assert set(prices.close) == {20.0}
    assert 0.90 not in set(facts.value)


def test_same_config_and_data_give_same_hashes(tmp_path, monkeypatch):
    from backend.app.analysis import service
    from backend.app.db.session import initialize_database

    _seed(initialize_database(tmp_path / "hash.sqlite3"), monkeypatch)
    settings = _roe_only_settings()
    selection = [{"symbol": "TAA", "sector": "technology"}]
    first = service.analyze_cached(selection, date(2026, 8, 20), settings)
    second = service.analyze_cached(selection, date(2026, 8, 20), settings)
    assert (first["data_hash"], first["result_hash"]) == (
        second["data_hash"],
        second["result_hash"],
    )
    changed = settings.model_copy(deep=True)
    changed.sector_metrics["sets"]["roe_only"]["metrics"]["roe"]["upper"] = 0.5
    third = service.analyze_cached(selection, date(2026, 8, 20), changed)
    assert third["data_hash"] == first["data_hash"]
    assert third["result_hash"] != first["result_hash"]


def test_news_fetched_after_cutoff_is_not_known_even_if_published_before(tmp_path, monkeypatch):
    """A headline dated 07-30 but first fetched 08-05 did not exist for a 07-31 analysis."""
    from backend.app.data import store
    from backend.app.db.session import initialize_database

    monkeypatch.setattr(store, "engine", initialize_database(tmp_path / "news.sqlite3"))
    published = datetime(2026, 7, 30, 3, tzinfo=UTC)
    item = {
        "title": "TAA báo lãi kỷ lục",
        "url": "https://example.invalid/n1",
        "published_at": published.isoformat(),
    }
    store.save_news(_batch([item], datetime(2026, 8, 5, tzinfo=UTC), tag="n1"), "TAA")
    cutoff = datetime(2026, 7, 31, 16, 59, tzinfo=UTC)
    assert store.get_news(["TAA"], 30, known_at=cutoff, source="VCI").empty
    later = store.get_news(["TAA"], 30, known_at=datetime(2026, 8, 6, tzinfo=UTC), source="VCI")
    assert later.title.tolist() == ["TAA báo lãi kỷ lục"]


# --- Stage 2 review A: volatile margins, one measurable criterion -----------------------------

VOLATILE = (0.05, 0.15) * 6  # mean 0.10, population std 0.05 -> CV 0.50 >= 0.25
STABLE = (0.10,) * 12  # CV 0


def _steel(gross_margin, history, metrics=METRICS):
    inputs = _inputs("steel", value=1.0, history=12)
    inputs["gross_margin"] = IndicatorInput("gross_margin", gross_margin, None, "2026-Q2", history)
    inputs["ev_ebitda"] = IndicatorInput("ev_ebitda", 3.0, None, "2026-Q2", (8.0,) * 12)
    inputs["net_debt_ebitda"] = IndicatorInput("net_debt_ebitda", 5.0, None, "2026-Q2", (1.0,) * 12)
    return score_fa_group({"TST": inputs}, {"TST": "steel"}, metrics)["TST"]


def test_margin_peak_caps_flattering_scores_and_keeps_the_uncapped_score():
    fa = _steel(0.30, VOLATILE)  # above every own quarter: P100 >= P80
    summary = fa.breakdown["_summary"]
    assert {"VOLATILE_MARGIN", "MARGIN_PEAK_CAP"} <= set(summary["flags"])
    check = summary["margin_check"]
    assert check["volatile"] is True and check["peak"] is True
    assert check["signal"]["metric"] == "gross_margin"
    assert check["signal"]["history_cv"] == 0.5
    assert fa.breakdown["gross_margin"]["score"] == 50.0
    assert fa.breakdown["gross_margin"]["margin_cap"]["uncapped_score"] == 100.0
    assert fa.breakdown["ev_ebitda"]["score"] == 50.0  # cheap at the peak: capped too
    # Low scores are never raised: net debt/EBITDA 5 (> upper 4, worse than history) stays.
    assert fa.breakdown["net_debt_ebitda"]["score"] == 0.0
    assert "margin_cap" not in fa.breakdown["net_debt_ebitda"]
    assert "margin_cap" not in fa.breakdown["pb"]  # not a margin-sensitive metric
    assert summary["score_before_margin_cap"] > fa.score


def test_stable_margin_at_its_own_peak_is_not_volatile_whatever_the_sector():
    fa = _steel(0.30, STABLE)  # steel, but this company's margin never moved
    summary = fa.breakdown["_summary"]
    assert summary["margin_check"]["volatile"] is False and summary["margin_check"]["peak"] is False
    assert not {"VOLATILE_MARGIN", "MARGIN_PEAK_CAP"} & set(summary["flags"])
    assert summary["score_before_margin_cap"] == fa.score


def test_volatile_margin_below_peak_is_flagged_but_not_capped():
    fa = _steel(0.10, VOLATILE)  # at the middle of its own history
    summary = fa.breakdown["_summary"]
    assert "VOLATILE_MARGIN" in summary["flags"] and "MARGIN_PEAK_CAP" not in summary["flags"]
    assert summary["margin_check"]["peak"] is False
    assert "margin_cap" not in fa.breakdown["ev_ebitda"]


def test_mean_margin_not_positive_is_a_cv_vote_only():
    # Mean <= 0: CV undefined and counted as volatile; spread 1.5 pp is below std/MAD.
    fa = _steel(0.30, (-0.02, 0.01) * 6)
    check = fa.breakdown["_summary"]["margin_check"]
    assert check["signal"]["history_cv"] is None
    assert check["volatile_by_measure"] == {"cv": True, "std_pp": False, "mad_pp": False}
    assert check["votes"] == 1 and check["volatile"] is False  # 1/3 < 2 votes


def test_default_decision_is_two_of_three_votes():
    import copy

    assert METRICS["volatile_margin"]["measure"] == "vote"
    assert METRICS["volatile_margin"]["min_votes"] == 2
    # CV and std vote yes, MAD no (two 1-quarter shocks around a flat median): 2/3 -> volatile.
    two = (0.10,) * 8 + (0.0, 0.20, 0.0, 0.20)
    check = _steel(0.30, two).breakdown["_summary"]["margin_check"]
    assert check["volatile_by_measure"] == {"cv": True, "std_pp": True, "mad_pp": False}
    assert check["votes"] == 2 and check["volatile"] is True and check["peak"] is True
    metrics = copy.deepcopy(METRICS)
    metrics["volatile_margin"]["min_votes"] = 3
    check = _steel(0.30, two, metrics).breakdown["_summary"]["margin_check"]
    assert check["volatile"] is False and check["peak"] is False


def test_margin_check_unavailable_without_enough_margin_history():
    fa = _steel(0.30, VOLATILE[:11])
    summary = fa.breakdown["_summary"]
    assert "MARGIN_CHECK_UNAVAILABLE" in summary["flags"]
    assert summary["margin_check"]["volatile"] is None and summary["margin_check"]["peak"] is None
    assert fa.breakdown["ev_ebitda"]["score"] > 50  # no cap without evidence of a peak


@pytest.mark.parametrize(
    ("sector", "signal"),
    [("retail", "gross_margin"), ("consumer_staples", "net_margin"), ("general", "net_margin")],
)
def test_same_criterion_applies_to_every_set_with_a_margin(sector, signal):
    inputs = _inputs(sector, value=1.0, history=12)
    inputs[signal] = IndicatorInput(signal, 0.30, None, "2026-Q2", VOLATILE)
    fa = score_fa_group({"T": inputs}, {"T": sector}, METRICS)["T"]
    check = fa.breakdown["_summary"]["margin_check"]
    assert check["signal"]["metric"] == signal and check["peak"] is True
    assert check["capped_metrics"] and all(
        fa.breakdown[m]["score"] <= 50 for m in check["capped_metrics"]
    )


@pytest.mark.parametrize("sector", ["banking", "securities"])
def test_sets_without_a_margin_are_not_evaluated(sector):
    fa = score_fa_group({"T": _inputs(sector)}, {"T": sector}, METRICS)["T"]
    assert fa.breakdown["_summary"]["margin_check"] is None
    assert not any("MARGIN" in f or "CYCL" in f for f in fa.breakdown["_summary"]["flags"])


def test_switch_off_keeps_classification_but_never_caps():
    import copy

    metrics = copy.deepcopy(METRICS)
    metrics["volatile_margin"]["enabled"] = False
    fa = _steel(0.30, VOLATILE, metrics)
    summary = fa.breakdown["_summary"]
    assert summary["margin_check"]["volatile"] is True and summary["margin_check"]["peak"] is True
    assert "VOLATILE_MARGIN" in summary["flags"] and "MARGIN_PEAK_CAP" not in summary["flags"]
    assert fa.breakdown["gross_margin"]["score"] == 100.0
    assert summary["score_before_margin_cap"] == fa.score


def test_three_dispersion_measures_and_the_low_mean_case():
    import copy

    from backend.app.analysis.fa import margin_dispersion

    # Low mean (VIC-like): CV explodes while the spread in percentage points is moderate.
    low_mean = (0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.10, -0.06)
    stats = margin_dispersion(low_mean)
    assert stats["cv"] > 4 and 0.03 < stats["std_pp"] < 0.04 and stats["mad_pp"] == 0.0
    votes = {}
    for measure in ("cv", "std_pp", "mad_pp"):
        metrics = copy.deepcopy(METRICS)
        metrics["volatile_margin"]["measure"] = measure
        fa = _steel(0.30, low_mean, metrics)
        check = fa.breakdown["_summary"]["margin_check"]
        assert check["measure"] == measure and set(check["volatile_by_measure"]) == {
            "cv",
            "std_pp",
            "mad_pp",
        }
        votes[measure] = check["volatile"]
    # Default thresholds (cv 0.25, std 4pp, MAD 3pp): only CV calls this volatile.
    assert votes == {"cv": True, "std_pp": False, "mad_pp": False}


def test_cyclical_sector_flag_only_after_the_list_is_approved():
    import copy

    fa = _steel(0.10, VOLATILE)
    assert "CYCLICAL_SECTOR" not in fa.breakdown["_summary"]["flags"]  # proposed, not approved
    metrics = copy.deepcopy(METRICS)
    metrics["cyclical_sectors"]["approved"] = True
    fa = _steel(0.10, VOLATILE, metrics)
    assert "CYCLICAL_SECTOR" in fa.breakdown["_summary"]["flags"]
    assert fa.score == _steel(0.10, VOLATILE).score  # label only, never a score change
