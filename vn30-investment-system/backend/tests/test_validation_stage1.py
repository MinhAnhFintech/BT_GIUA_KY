"""Stage 1 validation: units, missing sessions, accounting identity, restatements.

Numbers mirror real VCI magnitudes (HPG 2026-Q2) but are SYNTHETIC fixtures.
"""

from datetime import date

import pandas as pd

from backend.app.data.quality import (
    balance_gap,
    missing_sessions,
    price_unit_multiplier,
    revisions,
)


def test_price_unit_detected_from_market_cap_cross_check():
    # 8.44bn shares, market cap 169,703bn VND -> 20,100 VND/share; stored close 20.1
    assert price_unit_multiplier(20.1, 169_703_586_852_000, 8_442_964_520) == 1000
    assert price_unit_multiplier(20_100, 169_703_586_852_000, 8_442_964_520) == 1
    # Real 2026-Q2 gaps (market cap valued off the quarter end): unit still resolved
    assert price_unit_multiplier(23.30, 169_703_586_852_000, 8_442_964_520) == 1000  # HPG 1.16
    assert price_unit_multiplier(13.55, 53_437_038_380_000, 5_343_703_838) == 1000  # SHB 1.36
    # Neither scale within 2x (e.g. price in millions): unit cannot be verified
    assert price_unit_multiplier(0.0201, 169_703_586_852_000, 8_442_964_520) is None


def test_market_cap_consistency_uses_valuation_session_not_quarter_end():
    from backend.app.data.quality import market_cap_price_gap

    # SHB 2026-Q2 (real magnitudes): cap/shares = 10,000 VND = close of 2026-10-09,
    # while the 2026-06-30 close was 13.55 (a real -26% move, confirmed on KBS).
    cap, shares = 53_437_038_380_000, 5_343_703_838
    closes = [(date(2026, 6, 30), 13.55), (date(2026, 10, 8), 10.05), (date(2026, 10, 9), 10.0)]
    assert market_cap_price_gap(closes, cap, shares, 1000, date(2026, 10, 10)) == (
        date(2026, 10, 9),
        0.0,
    )
    # Fetched before the 10-09 close: the 10-08 close is still a candidate (0.5% gap).
    session, gap = market_cap_price_gap(closes, cap, shares, 1000, date(2026, 10, 8))
    assert session == date(2026, 10, 8) and round(gap, 4) == 0.005
    # A 2-for-1 split left unadjusted in the stored series halves the price: caught.
    unadjusted = [(d, c * 2) for d, c in closes]
    assert market_cap_price_gap(unadjusted, cap, shares, 1000, date(2026, 10, 10))[1] > 0.02


def test_missing_sessions_only_inside_own_listing_window():
    calendar = [date(2026, 1, d) for d in (5, 6, 7, 8, 9)]
    assert missing_sessions([date(2026, 1, 6), date(2026, 1, 8)], calendar) == [date(2026, 1, 7)]
    assert missing_sessions([], calendar) == []


def test_balance_identity_uses_any_sector_label_variant():
    corporate = {
        "balance:TỔNG CỘNG TÀI SẢN": 278_929.0,
        "balance:NỢ PHẢI TRẢ": 137_413.0,
        "balance:Vốn chủ sở hữu": 141_516.0,
    }
    assert balance_gap(corporate) == 0
    bank = {
        "balance:TỔNG TÀI SẢN": 100.0,
        "balance:TỔNG NỢ PHẢI TRẢ": 90.0,
        "balance:VỐN CHỦ SỞ HỮU": 8.0,
    }
    assert round(balance_gap(bank), 4) == 0.02
    assert balance_gap({"balance:TỔNG TÀI SẢN": 100.0}) is None


def test_duplicated_bank_labels_stay_distinct_metrics(tmp_path, monkeypatch):
    """Regression: ACB 2026-Q2 'Chứng khoán kinh doanh' net 5,762bn vs gross 5,934bn."""
    from datetime import UTC, datetime

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from backend.app.data import store
    from backend.app.data.contracts import Provenance, ProviderBatch
    from backend.app.db.models import FundamentalValue
    from backend.app.db.session import initialize_database

    engine = initialize_database(tmp_path / "dup.sqlite3")
    monkeypatch.setattr(store, "engine", engine)
    rows = [
        ("Chứng khoán kinh doanh", "Trading securities, net", "trading_securities_net", 5762.11),
        ("Chứng khoán kinh doanh", "Trading securities", "trading_securities", 5933.956),
        ("Tài sản Có khác", "Other assets", "other_assets", 16631.94),
        ("Tài sản Có khác", "Other assets", "other_assets", 3721.084),
        ("TỔNG TÀI SẢN", "Total assets", "total_assets", 100.0),
    ]
    records = [
        {"item": a, "item_en": b, "item_id": c, "unit": "VND", "statement": "balance", "2026-Q2": v}
        for a, b, c, v in rows
    ]
    batch = ProviderBatch(
        records,
        Provenance("vnstock/VCI", "SYNTHETIC", datetime.now(UTC), date(2026, 10, 10), "d" * 64),
    )
    store.save_fundamentals("ACB", batch)
    with Session(engine) as session:
        stored = dict(
            session.execute(select(FundamentalValue.metric, FundamentalValue.value)).all()
        )
    assert {k: float(v) for k, v in stored.items()} == {
        "balance:Chứng khoán kinh doanh [Trading securities, net]": 5762.11,
        "balance:Chứng khoán kinh doanh [Trading securities]": 5933.956,
        "balance:Tài sản Có khác [Other assets]": 16631.94,
        "balance:Tài sản Có khác [Other assets] #2": 3721.084,
        "balance:TỔNG TÀI SẢN": 100.0,  # unique labels are unchanged
    }


def test_restatement_detection_compares_same_metric_and_period():
    key = {"metric": ["income:Doanh thu thuần"] * 2, "period_type": ["quarter"] * 2}
    periods = [date(2026, 3, 31), date(2026, 6, 30)]
    older = pd.DataFrame({**key, "period_end": periods, "value": [100.0, 200.0]})
    newer = pd.DataFrame({**key, "period_end": periods, "value": [100.0, 210.0]})
    changed = revisions(older, newer)
    assert changed.period_end.tolist() == [date(2026, 6, 30)]
    assert revisions(older, older).empty
