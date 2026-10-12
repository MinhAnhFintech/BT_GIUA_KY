"""Synthetic source responses only; real VCI data never enters regression fixtures."""

import hashlib
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.app.data import store
from backend.app.data.providers import VnstockFundamentalsProvider
from backend.app.data.updater import FINANCIAL_KINDS, DataUpdater
from backend.app.db.session import initialize_database


def test_four_requests_cover_all_periods_and_keep_raw_missing_values(monkeypatch):
    calls = []
    raw = [
        {"year": 2018, "quarter": 1, "value": 1},
        {"year": 2026, "quarter": 2, "value": None},
        {"year": 2025, "quarter": 5, "value": 2},
    ]

    def request(**kwargs):
        calls.append(kwargs)
        return {
            "data": raw
            if kwargs["url"].endswith("statistics-financial")
            else {"quarters": raw[:2], "years": raw[2:]}
        }

    financial = SimpleNamespace(client=SimpleNamespace(send_request=request))
    monkeypatch.setitem(sys.modules, "vnstock.explorer.vci", SimpleNamespace(financial=financial))
    provider = VnstockFundamentalsProvider("VCI")
    monkeypatch.setattr(provider, "wait", lambda: None)
    monkeypatch.setattr(
        provider,
        "_vci",
        lambda symbol: SimpleNamespace(base_url="https://example.invalid", headers={}),
    )
    manifest = provider.probe_manifest("TAA")
    assert len(calls) == 4 and len(manifest) == 8
    assert manifest["quarter_ratio"][0] == "2026-Q2"
    assert manifest["year_balance"][0] == "2025"
    assert pd.isna(provider._raw_reports["TAA", "income_statement", "quarter"].iloc[0].value)


def setup_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "engine", initialize_database(tmp_path / "manifest.sqlite3"))
    updater = DataUpdater()
    state = {
        f"{period}_{kind}": (
            "2026-Q2" if period == "quarter" else "2025",
            hashlib.sha256(name.encode()).hexdigest(),
        )
        for period in ("quarter", "year")
        for kind in FINANCIAL_KINDS
        for name in [f"{period}_{kind}"]
    }
    calls = []
    values = {name: 100 for name in state}
    failed = set()

    def fetch(kind):
        def implementation(symbol, period):
            name = f"{period}_{kind}"
            calls.append(name)
            if name in failed:
                raise TimeoutError("SYNTHETIC source outage")
            return pd.DataFrame(
                [{"item": "TEST_ONLY", state[name][0]: values[name], "unit": "VND"}]
            )

        return implementation

    updater.fundamentals_provider = SimpleNamespace(
        source="VCI",
        probe_manifest=lambda symbol: dict(state),
        income_statement=fetch("income"),
        balance_sheet=fetch("balance"),
        cash_flow=fetch("cashflow"),
        ratio=fetch("ratio"),
    )
    functions = dict(
        zip(
            FINANCIAL_KINDS,
            [
                updater.fundamentals_provider.income_statement,
                updater.fundamentals_provider.balance_sheet,
                updater.fundamentals_provider.cash_flow,
                updater.fundamentals_provider.ratio,
            ],
            strict=True,
        )
    )

    def refresh():
        as_of = datetime.now(UTC).date()
        _, detail = updater._financials_unchanged("TAA", as_of)
        for name in state:
            period, kind = name.split("_", 1)
            unchanged = updater._statement_decisions[name]
            updater._financial_statement(
                "TAA",
                kind,
                functions[kind],
                period,
                as_of,
                unchanged=unchanged,
                force=not unchanged,
            )
        return detail

    return refresh, state, calls, values, failed


def test_same_day_balance_revision_refreshes_only_changed_statement(tmp_path, monkeypatch):
    refresh, state, calls, values, _ = setup_manifest(tmp_path, monkeypatch)
    refresh()
    assert len(calls) == 8
    assert refresh()["changed_statements"] == [] and len(calls) == 8
    state["quarter_balance"] = "2026-Q2", "a" * 64
    values["quarter_balance"] = 125
    assert refresh()["changed_statements"] == ["quarter_balance"]
    assert calls[-1] == "quarter_balance" and len(calls) == 9
    frame = store.get_fundamentals("TAA", source="VCI")
    assert frame.loc[
        frame.metric.eq("balance:TEST_ONLY") & frame.period_type.eq("quarter"), "value"
    ].tolist() == [125]


def test_failed_revision_is_not_acknowledged_or_skipped_on_retry(tmp_path, monkeypatch):
    refresh, state, calls, _, failed = setup_manifest(tmp_path, monkeypatch)
    refresh()
    state["quarter_cashflow"] = "2026-Q2", "c" * 64
    failed.add("quarter_cashflow")
    with pytest.raises(TimeoutError):
        refresh()
    failed.clear()
    assert refresh()["changed_statements"] == ["quarter_cashflow"]
    assert calls.count("quarter_cashflow") == 3


def test_company_type_listing_is_loaded_once_across_symbols(monkeypatch):
    from backend.app.data.providers import _vci_finance_class

    calls = []

    class Finance:
        def __init__(self, **kwargs):
            self.symbol = kwargs["symbol"]
            self.kind = self._get_company_type()

    class Listing:
        def __init__(self, **kwargs):
            pass

        def symbols_by_industries(self):
            calls.append("listing")
            return pd.DataFrame(
                [
                    {"symbol": symbol, "icb_level": 4, "com_type_code": "CT"}
                    for symbol in ("TAA", "TAB")
                ]
            )

    monkeypatch.setitem(
        sys.modules, "vnstock.explorer.vci.financial", SimpleNamespace(Finance=Finance)
    )
    monkeypatch.setitem(
        sys.modules, "vnstock.explorer.vci.listing", SimpleNamespace(Listing=Listing)
    )
    _vci_finance_class.cache_clear()
    try:
        provider = VnstockFundamentalsProvider("VCI")
        assert provider._vci("TAA").kind == provider._vci("TAB").kind == "CT"
        other = VnstockFundamentalsProvider("VCI")
        assert other._vci("TAA") is provider._vci("TAA")
        assert calls == ["listing"]
    finally:
        _vci_finance_class.cache_clear()


# --- sources-1.6.0: optional ratio-table sentinel between full checks -------------------------


def setup_sentinel(tmp_path, monkeypatch, hours=12):
    """Like setup_manifest, but the provider honours ``kinds`` and counts source requests."""
    refresh, state, calls, values, failed = setup_manifest(tmp_path, monkeypatch)
    from backend.app.data import updater as updater_module

    requests = []

    def probe_manifest(symbol, kinds=FINANCIAL_KINDS):
        requests.extend(kinds)
        return {n: v for n, v in state.items() if n.split("_", 1)[1] in kinds}

    owner = refresh.__closure__  # the DataUpdater instance lives in the closure
    updater = next(c.cell_contents for c in owner if isinstance(c.cell_contents, DataUpdater))
    updater.fundamentals_provider.probe_manifest = probe_manifest
    updater.settings = updater.settings.model_copy(deep=True)
    updater.settings.sources["financial_full_check_hours"] = hours
    clock = {"now": datetime.now(UTC)}
    real = updater_module.datetime

    class FrozenDatetime(real):
        @classmethod
        def now(cls, tz=None):
            return clock["now"]

    monkeypatch.setattr(updater_module, "datetime", FrozenDatetime)
    monkeypatch.setattr(store, "datetime", FrozenDatetime, raising=False)
    return refresh, state, calls, values, requests, clock


def test_default_config_keeps_the_full_check_every_refresh():
    from backend.app.core.config import load_settings

    assert load_settings().sources["financial_full_check_hours"] == 0


def test_sentinel_checks_one_table_within_the_window_and_downloads_nothing(tmp_path, monkeypatch):
    refresh, _, calls, _, requests, _ = setup_sentinel(tmp_path, monkeypatch)
    first = refresh()
    assert first["check_mode"] == "FULL" and len(requests) == 4 and len(calls) == 8
    requests.clear()
    second = refresh()
    assert second["check_mode"] == "SENTINEL" and second["source_requests"] == 1
    assert requests == ["ratio"] and second["changed_statements"] == [] and len(calls) == 8


def test_sentinel_change_runs_the_full_check_and_downloads_only_changed(tmp_path, monkeypatch):
    refresh, state, calls, values, requests, _ = setup_sentinel(tmp_path, monkeypatch)
    refresh()
    requests.clear()
    state["quarter_ratio"] = "2026-Q3", "e" * 64  # a new period appears in the ratio table
    state["quarter_income"] = "2026-Q3", "d" * 64
    values["quarter_ratio"] = values["quarter_income"] = 7
    detail = refresh()
    assert detail["check_mode"] == "SENTINEL_CHANGED_FULL"
    assert requests == ["ratio", "income", "balance", "cashflow"]
    assert sorted(detail["changed_statements"]) == ["quarter_income", "quarter_ratio"]
    assert calls[-2:] == ["quarter_income", "quarter_ratio"]


def test_sentinel_trade_off_is_bounded_by_the_full_check_window(tmp_path, monkeypatch):
    """Documented limitation: a balance-only revision inside the window is not seen by the
    sentinel; once the window has passed, the full check finds and downloads it."""
    refresh, state, calls, values, requests, clock = setup_sentinel(tmp_path, monkeypatch, 12)
    refresh()
    state["quarter_balance"] = "2026-Q2", "b" * 64
    values["quarter_balance"] = 125
    clock["now"] += timedelta(hours=11)
    assert refresh()["check_mode"] == "SENTINEL" and "quarter_balance" not in calls[8:]
    clock["now"] += timedelta(hours=2)
    requests.clear()
    detail = refresh()
    assert detail["check_mode"] == "FULL" and len(requests) == 4
    assert detail["changed_statements"] == ["quarter_balance"] and calls[-1] == "quarter_balance"
