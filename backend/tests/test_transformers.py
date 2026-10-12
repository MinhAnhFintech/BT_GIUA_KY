from datetime import date

import pandas as pd
import pytest

from app.services import transformers as tf

B = 1e9  # 1 tỷ đồng


# ------------------------------------------------------------------ giá


def test_clean_prices_filters_range_dedupes_and_drops_invalid():
    df = pd.DataFrame(
        {
            "time": ["2026-01-01 07:00:00", "2026-01-02", "2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"],
            "open": [10, 10, 10.5, 11, -1, 12],
            "high": [11, 11, 11.5, 12, 12, 11],  # 2026-01-07: high < open -> OHLC lệch
            "low": [9, 9, 9.5, 10, 10, 10],
            "close": [10.5, 10.5, 11, 11.5, 11, 11],
            "volume": [100, 100, 200, 300, 400, 500],
        }
    )
    result = tf.clean_prices(df, start=date(2026, 1, 2), end=date(2026, 1, 31))

    dates = [r["trade_date"] for r in result.rows]
    assert dates == [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 7)]
    assert result.rows[0]["close"] == 11  # bản ghi trùng ngày: giữ bản sau
    assert result.dropped == 1  # giá âm
    assert any("không nhất quán" in w for w in result.warnings)


def test_detect_price_adjustment():
    fetched = [{"trade_date": date(2026, 1, 5), "close": 10.0}]
    assert not tf.detect_price_adjustment(fetched, {date(2026, 1, 5): 10.0})
    assert tf.detect_price_adjustment(fetched, {date(2026, 1, 5): 12.0})
    assert not tf.detect_price_adjustment(fetched, {})


# ------------------------------------------------------------------ BCTC


def test_parse_period_and_period_end():
    assert tf.parse_period("2025") == (2025, 0)
    assert tf.parse_period("2026-Q2") == (2026, 2)
    assert tf.parse_period("item_id") is None
    assert tf.period_end((2025, 0)) == date(2025, 12, 31)
    assert tf.period_end((2024, 1)) == date(2024, 3, 31)
    assert tf.period_end((2024, 2)) == date(2024, 6, 30)


def test_statement_to_periods_handles_duplicate_ids_and_columns():
    df = pd.DataFrame(
        [["Nguyên giá", "cost", 1.0, 9.0], ["Nguyên giá", "cost", 2.0, 9.0], ["Tổng", "total_assets", float("nan"), 9.0]],
        columns=["item", "item_id", "2025", "2025"],
    )
    periods = tf.statement_to_periods(df)
    assert list(periods) == [(2025, 0)]  # cột trùng nhãn: giữ cột đầu
    assert periods[(2025, 0)] == {"cost": 1.0, "cost__2": 2.0, "total_assets": None}


def _statements(periods: dict[tuple[int, int], dict[str, float]]) -> tf.StatementSet:
    """Dựng bộ BCTC giả lập kiểu doanh nghiệp thường (đơn vị đồng)."""
    inc, bal, cfs = {}, {}, {}
    for p, v in periods.items():
        inc[p] = {
            "net_sales": v["revenue"],
            "gross_profit": v["revenue"] * 0.4,
            "attributable_to_parent_company": v["ni"],
            "net_accounting_profit_loss_before_tax": v["ni"] * 1.25,
            "interest_expenses": -v.get("interest", 0.0),
        }
        bal[p] = {
            "total_assets": v["assets"],
            "current_assets": v["assets"] * 0.5,
            "current_liabilities": v["assets"] * 0.25,
            "inventories_net": v["assets"] * 0.05,
            "liabilities": v["assets"] - v["equity"],
            "owners_equity": v["equity"],
            "minority_interests": 0.0,
            "short_term_borrowings": 0.0,
            "long_term_borrowings": 0.0,
            "cash_and_cash_equivalents": 0.0,
            "paid_in_capital": 1_000 * B,  # 100 triệu cổ phiếu
        }
        cfs[p] = {
            "net_cash_inflows_outflows_from_operating_activities": v["ni"] * 1.1,
            "depreciation_and_amortization": v.get("da", 0.0),
            "dividends_paid": -v.get("div", 0.0),
        }
    return {"income_statement": inc, "balance_sheet": bal, "cash_flow": cfs}


def test_annual_ratios_use_average_equity_and_current_shares_for_valuation():
    bases = tf.extract_bases(
        _statements(
            {
                (2024, 0): {"revenue": 900 * B, "ni": 90 * B, "assets": 1_800 * B, "equity": 900 * B},
                (2025, 0): {"revenue": 1_000 * B, "ni": 100 * B, "assets": 2_200 * B, "equity": 1_100 * B,
                            "div": 20 * B},
            }
        )
    )
    # Giá điều chỉnh 20 (nghìn đồng); hiện có 125 triệu CP (đã phát hành thêm sau kỳ BCTC)
    prices = {date(2025, 12, 31): (date(2025, 12, 31), 20.0)}
    records = tf.build_financial_records(bases, price_lookup=prices.get, current_shares=125e6)
    r = {(x["year"], x["quarter"]): x for x in records}[(2025, 0)]

    assert r["roe"] == pytest.approx(100 / 1_000 * 100)  # NI / bình quân VCSH (900+1100)/2
    assert r["roa"] == pytest.approx(100 / 2_000 * 100)
    assert r["gross_margin"] == pytest.approx(40)
    assert r["net_margin"] == pytest.approx(10)
    assert r["eps"] == pytest.approx(100 * B / 100e6)  # = 1.000 đ, theo số CP của kỳ
    assert r["bvps"] == pytest.approx(1_100 * B / 100e6)
    assert r["debt_to_equity"] == pytest.approx(1.0)
    assert r["current_ratio"] == pytest.approx(2.0)
    assert r["quick_ratio"] == pytest.approx((0.5 - 0.05) / 0.25)

    market_cap = 20_000 * 125e6  # 2.500 tỷ
    assert r["market_cap"] == pytest.approx(market_cap / B)
    assert r["pe"] == pytest.approx(market_cap / (100 * B))
    assert r["pb"] == pytest.approx(market_cap / (1_100 * B))
    assert r["ps"] == pytest.approx(market_cap / (1_000 * B))
    assert r["dividend_yield"] == pytest.approx(20 * B / market_cap * 100)
    assert r["revenue"] == pytest.approx(1_000)  # lưu theo tỷ đồng
    assert r["raw_data"]["valuation"]["shares_basis"] == 125e6

    # 2024 không có giá -> không định giá, ROE dùng VCSH cuối kỳ vì thiếu năm trước
    r24 = {(x["year"], x["quarter"]): x for x in records}[(2024, 0)]
    assert r24["pe"] is None and r24["market_cap"] is None
    assert r24["roe"] == pytest.approx(90 / 900 * 100)


def test_quarterly_ratios_are_ttm_and_need_four_consecutive_quarters():
    quarters = {
        (2025, 1): 10, (2025, 2): 20, (2025, 3): 30, (2025, 4): 40, (2026, 1): 50,
    }
    bases = tf.extract_bases(
        _statements(
            {p: {"revenue": ni * 10 * B, "ni": ni * B, "assets": 1_000 * B, "equity": 500 * B} for p, ni in quarters.items()}
        )
    )
    records = {(x["year"], x["quarter"]): x for x in tf.build_financial_records(
        bases, price_lookup=lambda d: None, current_shares=None
    )}

    # 2026-Q1: TTM = Q2..Q4/2025 + Q1/2026 = 140 tỷ; VCSH bình quân với Q1/2025
    assert records[(2026, 1)]["roe"] == pytest.approx(140 / 500 * 100)
    assert records[(2026, 1)]["eps"] == pytest.approx(140 * B / 100e6)
    assert records[(2026, 1)]["net_income"] == pytest.approx(50)  # cột gốc giữ số của riêng quý
    # 2025-Q3 chỉ có 3 quý -> không đủ TTM
    assert records[(2025, 3)]["roe"] is None
    assert records[(2026, 1)]["raw_data"]["ratio_basis"] == "TTM"


def test_quality_checks_flag_unbalanced_sheet_and_quarter_mismatch():
    annual = _statements({(2025, 0): {"revenue": 1_000 * B, "ni": 100 * B, "assets": 2_000 * B, "equity": 1_000 * B}})
    annual["balance_sheet"][(2025, 0)]["liabilities"] = 900 * B  # 900 + 1000 != 2000
    quarterly = _statements(
        {(2025, q): {"revenue": 200 * B, "ni": 25 * B, "assets": 2_000 * B, "equity": 1_000 * B} for q in range(1, 5)}
    )
    records = tf.build_financial_records(
        tf.extract_bases(annual),
        price_lookup=lambda d: None,
        current_shares=None,
        quarter_bases=tf.extract_bases(quarterly),
    )
    warnings = records[0]["raw_data"]["quality_warnings"]
    assert any("không cân" in w for w in warnings)
    assert any("revenue" in w for w in warnings)  # 4 x 200 = 800 != 1000
    assert not any("net_income" in w for w in warnings)  # 4 x 25 = 100 khớp


def test_bank_statements_skip_non_applicable_ratios():
    statements = {
        "income_statement": {(2025, 0): {"net_interest_income": 50 * B, "total_operating_income": 70 * B,
                                         "attributable_to_parent_company": 35 * B}},
        "balance_sheet": {(2025, 0): {"total_assets": 2_000 * B, "total_liabilities": 1_800 * B,
                                      "owners_equity": 200 * B, "charter_capital": 80 * B,
                                      "deposits_from_customers": 1_500 * B}},
        "cash_flow": {(2025, 0): {"net_cash_from_operating_activities": 10 * B}},
    }
    r = tf.build_financial_records(tf.extract_bases(statements), price_lookup=lambda d: None, current_shares=None)[0]
    assert r["raw_data"]["is_bank"] is True
    assert r["revenue"] == pytest.approx(70)
    assert r["operating_cash_flow"] == pytest.approx(10)
    assert r["gross_margin"] is None and r["current_ratio"] is None and r["asset_turnover"] is None
    assert r["shares_outstanding"] == pytest.approx(8e6)
