from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.services.analysis_service import StockAnalysisService
from app.services.fundamental_service import FundamentalService
from app.services.technical_service import TechnicalService


def _prices(closes, start=date(2024, 1, 1)) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "date": [start + timedelta(days=i) for i in range(len(closes))],
        "open": closes, "high": closes * 1.01, "low": closes * 0.99, "close": closes,
        "volume": np.full(len(closes), 1_000_000),
    })


def _rec(year, quarter=0, **kw):
    base = dict(
        year=year, quarter=quarter, roa=None, roe=None, net_income=None, total_assets=None,
        operating_cash_flow=None, long_term_debt=None, current_ratio=None, gross_margin=None,
        asset_turnover=None, net_margin=None, debt_to_equity=None, equity=None, revenue=None,
        dividend_yield=None, shares_outstanding=None, raw_data={},
    )
    base.update(kw)
    return SimpleNamespace(**base)


# ================================================================ kỹ thuật


def test_rsi_matches_wilder_formula():
    rng = np.random.default_rng(1)
    df = _prices(100 + rng.normal(0, 1, 300).cumsum())
    out = TechnicalService().indicators(df)
    delta = df["close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    expected = 100 - 100 / (1 + gain / loss)
    assert np.allclose(out["rsi14"].iloc[-100:], expected.iloc[-100:])
    assert out["ma200"].iloc[-1] == pytest.approx(df["close"].iloc[-200:].mean())


def test_uptrend_and_downtrend_detection():
    service = TechnicalService()
    up = service.analyze(_prices(np.linspace(50, 100, 260)))
    down = service.analyze(_prices(np.linspace(100, 50, 260)))
    assert up["trend"] == "UPTREND" and down["trend"] == "DOWNTREND"
    assert up["score"] > down["score"]
    assert up["returns_pct"]["1M"] > 0 > down["returns_pct"]["1M"]
    assert down["risk"]["max_drawdown_1y_pct"] < 0


def test_new_listing_uses_short_moving_averages():
    result = TechnicalService().analyze(_prices(np.linspace(10, 20, 80)))
    assert result["indicators"]["ma200"] is None
    assert result["trend"] == "UPTREND"
    assert "MA20/MA50" in result["signals"][0]["message"]


def test_macd_cross_detected():
    cross = TechnicalService._macd_cross
    assert cross(pd.DataFrame({"macd_hist": [-1.0, -0.5, -0.1, 0.2]}))["type"] == "bullish"
    assert cross(pd.DataFrame({"macd_hist": [0.5, 0.3, -0.1, -0.2]}))["type"] == "bearish"
    assert cross(pd.DataFrame({"macd_hist": [0.5, 0.3, 0.2, 0.1, 0.05]})) is None


# ================================================================ cơ bản


def test_piotroski_standard_full_score():
    prev = _rec(2024, roa=8, net_income=80, total_assets=1000, operating_cash_flow=90, long_term_debt=100,
                current_ratio=1.2, gross_margin=30, asset_turnover=0.9, equity=500)
    cur = _rec(2025, roa=10, net_income=100, total_assets=1100, operating_cash_flow=130, long_term_debt=90,
               current_ratio=1.5, gross_margin=32, asset_turnover=1.0, equity=600,
               raw_data={"statements": {"cash_flow": {"proceeds_from_issue_of_shares": 1e9}}})  # 0.2% VCSH
    result = FundamentalService().piotroski([prev, cur], financial=False)
    assert result["score"] == 9 and result["max_score"] == 9 and result["rating"] == "MẠNH"


def test_piotroski_flags_dilution_and_skips_missing_data():
    prev = _rec(2024, roa=8, net_income=80, total_assets=1000, equity=500)
    cur = _rec(2025, roa=6, net_income=60, total_assets=1000, equity=520,
               raw_data={"statements": {"cash_flow": {"proceeds_from_issue_of_shares": 50e9}}})  # 10% VCSH
    result = FundamentalService().piotroski([prev, cur], financial=False)
    by_key = {c["key"]: c["passed"] for c in result["criteria"]}
    assert by_key["no_dilution"] is False
    assert by_key["roa_improving"] is False
    assert by_key["gross_margin_improving"] is None  # thiếu dữ liệu -> không tính
    assert result["max_score"] < 9


def test_piotroski_financial_variant_has_five_criteria():
    prev = _rec(2024, roa=1.5, net_income=30, total_assets=2000, net_margin=40, debt_to_equity=10, equity=200)
    cur = _rec(2025, roa=1.6, net_income=35, total_assets=2200, net_margin=42, debt_to_equity=9.5, equity=230)
    result = FundamentalService().piotroski([prev, cur], financial=True)
    assert result["variant"] == "financial"
    assert len(result["criteria"]) == 5
    assert result["score"] == 4  # thiếu dữ liệu phát hành -> 4/4 tiêu chí áp dụng được
    assert result["normalized_9"] == 9


def test_valuation_series_has_no_look_ahead():
    # FY2024: LNST 100 tỷ, công bố 31/03/2025 (90 ngày). Trước đó chỉ có FY2023 = 50 tỷ.
    annual = [_rec(2023, net_income=50, equity=500), _rec(2024, net_income=100, equity=600)]
    prices = _prices(np.full(500, 10.0), start=date(2024, 6, 1))  # giá 10 nghìn đồng
    result = FundamentalService().valuation(prices, annual, [], shares=100e6, financial=False)
    history = {p["date"]: p["pe"] for p in result["history"]}
    market_cap_bn = 10 * 1000 * 100e6 / 1e9  # 1.000 tỷ
    before = max(d for d in history if d < date(2025, 3, 31))
    after = min(d for d in history if d > date(2025, 3, 31))
    assert history[before] == pytest.approx(market_cap_bn / 50)
    assert history[after] == pytest.approx(market_cap_bn / 100)


def test_ttm_growth_from_quarters():
    quarterly = [
        _rec(y, q, net_income=ni, revenue=ni * 10, roe=15)
        for (y, q), ni in {
            (2024, 3): 10, (2024, 4): 10, (2025, 1): 10, (2025, 2): 10,
            (2025, 3): 12, (2025, 4): 12, (2026, 1): 12, (2026, 2): 12,
        }.items()
    ]
    ttm = FundamentalService().ttm_metrics([], quarterly)
    assert ttm["net_income"] == pytest.approx(48)
    assert ttm["net_income_growth_pct"] == pytest.approx(20)
    assert ttm["basis"] == "4 quý đến Q2/2026"


def test_fa_score_reweights_missing_components():
    service = FundamentalService()
    result = service.score(None, {"roe": 25, "net_income_growth_pct": 25}, None)
    assert result["components"]["piotroski"] is None
    assert result["score"] == 100


def test_recommendation_thresholds():
    ta = {"score": 80, "trend": "UPTREND"}
    assert StockAnalysisService._recommend(80, ta, None)["action"] == "MUA"
    assert StockAnalysisService._recommend(80, ta, None)["confidence"] == "CAO"
    weak = {"score": 10, "trend": "DOWNTREND"}
    assert StockAnalysisService._recommend(20, weak, None)["action"] == "BÁN"
    assert StockAnalysisService._recommend(75, weak, None)["action"] == "NẮM GIỮ"
    assert StockAnalysisService._recommend(None, weak, None)["confidence"] == "THẤP"
