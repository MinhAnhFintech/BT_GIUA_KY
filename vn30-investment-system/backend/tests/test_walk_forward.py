"""Known-relation fixtures validate mechanisms, never market effectiveness."""

from copy import deepcopy
from datetime import timedelta

import pytest

from backend.app.backtest.synthetic import make_panel, run_synthetic
from backend.app.backtest.walk_forward import choose_cap, eligible_panel, evaluate, spearman
from backend.app.core.config import Settings, load_settings
from backend.app.jobs.control import JobCancelled


@pytest.fixture(scope="module")
def cfg():
    settings = load_settings().model_copy(deep=True)
    settings.backtest["random_baseline_runs"] = 3
    return settings


@pytest.fixture(scope="module")
def known(cfg):
    return run_synthetic(cfg)


def test_known_relation_positive_ic_and_complete_oos(cfg, known):
    assert known["dataset"] == "SYNTHETIC" and "không phải bằng chứng" in known["label"]
    assert set(known["runtime_versions"]) == {"python", "numpy", "pandas", "SQLAlchemy"}
    assert known["status"] == "COMPLETE"
    assert known["comparisons"]["FA_TA:on"]["mean_ic"] > 0.15
    assert known["split"]["test_periods"] > 0
    assert set(known["comparisons"]) == {
        n + ":" + c for n in cfg.backtest["ablations"] for c in ("on", "off")
    }
    for variant in known["walk_forward"].values():
        for d in variant["decisions"]:
            assert d["train_label_end"] <= d["date"]
            assert d["train_periods"] >= cfg.backtest["walk_forward_min_train_periods"]
    assert known["benchmarks"]["VN30"]["status"] == "UNAVAILABLE"


def test_random_relation_ic_near_zero(cfg):
    result = run_synthetic(cfg, {"relation": "random"})
    assert abs(result["comparisons"]["FA_TA:on"]["mean_ic"]) < 0.10


def test_costs_reduce_return_without_changing_selection(cfg, known):
    free = run_synthetic(cfg, {"buy_fee": 0, "sell_fee": 0, "sell_tax": 0, "slippage": 0})
    assert free["metrics"]["total_return"] > known["metrics"]["total_return"]
    assert free["walk_forward"]["FA_TA"]["decisions"] == known["walk_forward"]["FA_TA"]["decisions"]
    assert known["config_hash"] != free["config_hash"]


def test_future_test_labels_cannot_choose_cap():
    periods = [
        {"date": "2025-01-31", "next_execution_date": "2025-03-03"},
        {"date": "2025-02-28", "next_execution_date": "2025-04-01"},
        {"date": "2025-03-31", "next_execution_date": "2025-05-02"},
    ]
    quality = {
        c: {p["date"]: {"ic": 0.2 if c == "on" else 0.1} for p in periods} for c in ("on", "off")
    }
    chosen, train, _ = choose_cap(periods, quality, "2025-03-31", 1)
    assert chosen == "on" and len(train) == 1
    quality["off"]["2025-02-28"]["ic"] = 1
    quality["off"]["2025-03-31"]["ic"] = 1
    assert choose_cap(periods, quality, "2025-03-31", 1)[0] == "on"


def test_missing_values_never_become_zero_or_reweight(cfg):
    panel, _, _ = make_panel(cfg.backtest)
    panel[0]["TA"] = None
    panel[1]["status"] = "PARTIAL_ANALYSIS"
    accepted, excluded = eligible_panel(panel, 0, 20)
    assert len(excluded) == 2
    assert all(r["reason"] == "PARTIAL_ANALYSIS" for r in excluded)
    assert len(accepted) == len(panel) - 2


def test_illiquid_and_late_joiner_never_selected(cfg, known):
    assert any(
        r["symbol"] == "SIM00" and r["reason"] == "INSUFFICIENT_LIQUIDITY"
        for r in known["excluded"]
    )
    assert all(t["symbol"] != "SIM00" for t in known["trades"])
    panel, _, _ = make_panel(cfg.backtest)
    dates = sorted({r["date"] for r in panel})
    assert not [r for r in panel if r["symbol"] == "SIM29" and r["date"] in dates[:12]]


@pytest.mark.parametrize(
    "change,message",
    [
        ({"membership_basis": "CURRENT_UNIVERSE"}, "membership"),
        ({"execution_date": "2023-01-02"}, "Forward label"),
        ({"known_at": "2099-01-01T16:00:00+00:00"}, "known after"),
    ],
)
def test_panel_rejects_lookahead_or_unverified_membership(cfg, change, message):
    panel, _, _ = make_panel(cfg.backtest)
    panel[0].update(change)
    with pytest.raises(ValueError, match=message):
        eligible_panel(panel, 0, 20)


def test_repeat_is_reproducible(cfg, known):
    repeat = run_synthetic(cfg)
    assert known["config_hash"] == repeat["config_hash"]
    assert known["data_hash"] == repeat["data_hash"]
    assert known["walk_forward"] == repeat["walk_forward"]
    assert known["benchmarks"] == repeat["benchmarks"]


def test_cancellation_at_checkpoint(cfg):
    class Cancel:
        def checkpoint(self, *args):
            raise JobCancelled("cancel-test")

    with pytest.raises(JobCancelled):
        run_synthetic(cfg, control=Cancel())


def test_gap_between_periods_cannot_be_bridged(cfg):
    panel, bars, days = make_panel(cfg.backtest)
    missing = sorted({r["date"] for r in panel})[2]
    with pytest.raises(ValueError, match="cannot bridge"):
        evaluate([r for r in panel if r["date"] != missing], bars, days, cfg.backtest, 0)


def test_spearman_ties_and_degenerate_sample():
    assert spearman([1, 1, 3, 4], [2, 2, 6, 8]) == pytest.approx(1)
    assert spearman([1, 1, 1], [2, 3, 4]) is None
    assert spearman([1, 2], [2, 3]) is None


def test_top_n_exceeding_liquid_members_returns_reason_without_numbers(cfg):
    result = run_synthetic(cfg, {"top_n": 30})
    assert result["status"] == "UNAVAILABLE"
    assert result["reasons"] and result["metrics"] is None
    assert result["equity_curve"] == [] and result["trades"] == []


def test_backtest_uses_job_database_and_never_opens_default_research_db(cfg, tmp_path, monkeypatch):
    from sqlalchemy.orm import Session

    from backend.app.backtest.engine import run_backtest
    from backend.app.db import session as database
    from backend.app.db.models import BacktestRun
    from backend.app.jobs.control import JobControl

    engine = database.initialize_database(tmp_path / "job-only.sqlite3")

    def forbidden(*args):
        raise AssertionError("Must not open default research database")

    monkeypatch.setattr(database, "initialize_database", forbidden)
    result = run_backtest({"dataset": "synthetic"}, cfg, JobControl(engine, "not-present"))
    with Session(engine) as session:
        assert session.get(BacktestRun, result["backtest_run_id"]).mode == "SYNTHETIC"


@pytest.mark.parametrize(
    "key,value",
    [
        ("cap_modes", [True, False]),
        ("liquidity_window", 0),
        ("walk_forward_min_train_periods", 0),
        ("random_baseline_runs", 0),
    ],
)
def test_invalid_walk_forward_configuration_rejected(key, value):
    document = deepcopy(load_settings().model_dump())
    document["backtest"][key] = value
    with pytest.raises(ValueError):
        Settings.model_validate(document)


def test_future_input_one_second_after_close_is_rejected(cfg):
    from datetime import datetime

    panel, _, _ = make_panel(cfg.backtest)
    panel[0]["known_at"] = (
        datetime.fromisoformat(panel[0]["known_at"]) + timedelta(seconds=1)
    ).isoformat()
    with pytest.raises(ValueError, match="known after"):
        eligible_panel(panel, 0, 20)
