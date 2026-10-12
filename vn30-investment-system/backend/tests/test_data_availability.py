"""Availability report: bank NIM/CIR recomputed from statements (SYNTHETIC fixtures)."""

import pandas as pd

from scripts.data_availability import EARNING_ASSETS, bank_crosscheck

QUARTERS = ["2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]


def test_bank_cir_and_nim_are_ttm_over_statements():
    income = pd.DataFrame(
        [
            {
                "item": "Chi phí quản lý doanh nghiệp",
                "unit": "VND",
                **dict.fromkeys(QUARTERS, -30.0),
            },
            {"item": "Tổng thu nhập hoạt động", "unit": "VND", **dict.fromkeys(QUARTERS, 100.0)},
            {"item": "Thu nhập lãi thuần", "unit": "VND", **dict.fromkeys(QUARTERS, 8.0)},
        ]
    )
    # Earning assets 200 each line x 5 lines = 1000 at every quarter end.
    balance = pd.DataFrame(
        [
            {"item": label, "unit": "VND", **dict.fromkeys(QUARTERS, 200.0)}
            for label in EARNING_ASSETS
        ]
    )
    ratio = pd.DataFrame(
        [
            {"item": "Net Interest Margin", "unit": "ratio", "2026-Q2": 0.031},
            {"item": "CIR", "unit": "ratio", "2026-Q2": -0.30},
        ]
    )
    out = bank_crosscheck({"income": income, "balance": balance, "ratio": ratio})
    assert out["period"] == "2026-Q2"
    assert out["cir_computed"] == 0.30 and out["cir_vci"] == 0.30  # |120| / 400
    assert out["nim_computed"] == 32.0 / 1000.0 and out["nim_vci"] == 0.031


def test_missing_earning_asset_line_gives_no_nim_instead_of_zero():
    income = pd.DataFrame(
        [{"item": "Thu nhập lãi thuần", "unit": "VND", **dict.fromkeys(QUARTERS, 8.0)}]
    )
    balance = pd.DataFrame(
        [{"item": EARNING_ASSETS[0], "unit": "VND", **dict.fromkeys(QUARTERS, 200.0)}]
    )
    out = bank_crosscheck({"income": income, "balance": balance, "ratio": pd.DataFrame()})
    assert "nim_computed" not in out and out["nim_vci"] is None
