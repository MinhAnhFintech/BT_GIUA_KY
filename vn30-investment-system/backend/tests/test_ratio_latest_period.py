"""Regression: VCI ratios must come from the newest fiscal period, never the SDK's 2018 head.

All frames here are synthetic TEST_ONLY fixtures shaped like the VCI raw response.
"""

from datetime import date

import pandas as pd
import pytest

from backend.app.analysis.fa import extract_metric_from_financials
from backend.app.core.config import load_settings
from backend.app.data.providers import _select_vci_periods, _vci_ratio_units
from backend.app.data.updater import stale_period_issues

REQUIREMENTS = load_settings().data_requirements


def _raw_oldest_first() -> pd.DataFrame:
    """VCI /statistics-financial returns rows oldest-first, quarter 5 = annual."""
    rows = [
        {"year": str(year), "quarter": quarter, "yearReport": year, "roe": 0.1 + year / 1e5}
        for year in range(2018, 2026)
        for quarter in range(1, 6)
    ]
    rows += [{"year": "2026", "quarter": q, "yearReport": 2026, "roe": 0.179} for q in (1, 2)]
    return pd.DataFrame(rows)


def test_quarter_selection_keeps_newest_periods_not_2018():
    selected = _select_vci_periods(_raw_oldest_first(), "quarter", 12)
    periods = list(zip(selected.yearReport, selected.quarter, strict=True))
    assert periods[0] == (2026, 2)
    assert len(periods) == 12
    assert all(year >= 2023 for year, _ in periods)
    # SDK behaviour being guarded against: head(4) of the raw frame is 2018 only.
    assert set(_raw_oldest_first().head(4).yearReport) == {2018}


def test_annual_selection_excludes_quarters_and_starts_at_latest_year():
    selected = _select_vci_periods(_raw_oldest_first(), "year", 8)
    assert selected.quarter.eq(5).all()
    assert selected.yearReport.iloc[0] == 2025


def test_ratio_units_come_from_config_not_percent_labels():
    frame = pd.DataFrame(
        {
            "item": ["Năm", "ROE (%)", "Chưa biết"],
            "item_en": [None, "ROE (%)", "Unknown"],
            "item_id": ["year", "roe", "brand_new_field"],
            "2026-Q2": [2026, 0.179, 1.0],
        }
    )
    tagged = _vci_ratio_units(frame, load_settings().sources)
    assert "year" not in tagged.item_id.tolist()
    assert tagged.set_index("item_id").unit.to_dict() == {
        "roe": "ratio",
        "brand_new_field": "SOURCE_NATIVE_UNVERIFIED",
    }


def _ratio(columns: dict[str, float], item: str = "ROE (%)") -> pd.DataFrame:
    return pd.DataFrame([{"item": item, "item_en": item, "unit": "ratio", **columns}])


def test_reader_uses_latest_period_and_does_not_divide_fraction_by_100():
    ratio = _ratio({"2018-Q4": 0.2546, "2026-Q1": 0.16, "2026-Q2": 0.179})
    args = (None, None, None, ratio, "roe", "banking", REQUIREMENTS, date(2026, 10, 10))
    assert extract_metric_from_financials(*args) == (0.179, None)


def test_reader_rejects_ratio_table_that_only_has_2018():
    ratio = _ratio({"2018-Q3": 0.24, "2018-Q4": 0.2546})
    value, reason = extract_metric_from_financials(
        None, None, None, ratio, "roe", "banking", REQUIREMENTS, date(2026, 10, 10)
    )
    assert value is None
    assert "stale" in reason


def test_reader_rejects_period_after_analysis_date():
    ratio = _ratio({"2026-Q2": 0.179})
    value, reason = extract_metric_from_financials(
        None, None, None, ratio, "roe", "banking", REQUIREMENTS, date(2026, 5, 1)
    )
    assert value is None
    assert "after analysis date" in reason


def test_zero_placeholder_is_missing_and_signed_ratios_use_absolute_value():
    as_of = date(2026, 10, 10)
    nim = _ratio({"2026-Q2": 0.0}, "Net Interest Margin")
    assert (
        extract_metric_from_financials(None, None, None, nim, "nim", "securities", None, as_of)[0]
        is None
    )
    coverage = _ratio({"2026-Q2": -2.79}, "Loan Loss Reserves/NPLs")
    coverage["unit"] = "multiple"
    assert extract_metric_from_financials(
        None, None, None, coverage, "npl_coverage", "banking", REQUIREMENTS, as_of
    ) == (2.79, None)

    # CIR is computed from the income statement: |opex 4Q| / operating income 4Q.
    quarters = ["2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]
    income = pd.DataFrame(
        [
            {
                "item": "Chi phí quản lý doanh nghiệp",
                "unit": "VND",
                **dict.fromkeys(quarters, -8.0),
            },
            {"item": "Tổng thu nhập hoạt động", "unit": "VND", **dict.fromkeys(quarters, 25.0)},
        ]
    )
    value, reason = extract_metric_from_financials(
        income, None, None, None, "cir", "banking", REQUIREMENTS, as_of
    )
    assert reason is None and value == pytest.approx(0.32)
    short = income.drop(columns=["2025-Q3"])
    value, reason = extract_metric_from_financials(
        short, None, None, None, "cir", "banking", REQUIREMENTS, as_of
    )
    assert value is None and "4 quarters" in reason


def test_debt_ebitda_uses_vci_ttm_ebitda_from_ratio_table():
    balance = pd.DataFrame(
        [
            {"item": "Vay ngắn hạn", "unit": "VND", "2026-Q2": 60.0},
            {"item": "Vay dài hạn", "unit": "VND", "2026-Q2": 40.0},
        ]
    )
    ratio = pd.DataFrame([{"item": "EBITDA", "item_en": "EBITDA", "unit": "VND", "2026-Q2": 50.0}])
    assert extract_metric_from_financials(
        None, balance, None, ratio, "debt_ebitda", "steel", REQUIREMENTS, date(2026, 10, 10)
    ) == (2.0, None)


def test_securities_net_fvtpl_yoy_adds_negative_loss_line():
    income = pd.DataFrame(
        [
            {
                "item": "Lãi từ các tài sản tài chính ghi nhận thông qua lãi/lỗ ( FVTPL)",
                "unit": "VND",
                "2026-Q2": 1421.97,
                "2025-Q2": 1439.87,
            },
            {
                "item": "Lỗ các tài sản tài chính ghi nhận thông qua lãi lỗ (FVTPL)",
                "unit": "VND",
                "2026-Q2": -448.48,
                "2025-Q2": -666.21,
            },
        ]
    )
    value, reason = extract_metric_from_financials(
        income, None, None, None, "fvtpl_profit_yoy", "securities"
    )
    assert reason is None
    assert round(value, 4) == round((973.49 - 773.66) / 773.66, 4)


def test_company_event_headline_is_valid_neutral_news_but_unrelated_is_not():
    from datetime import UTC, datetime

    from backend.app.analysis.news import _contains, score_news

    stamp = datetime(2026, 10, 10, 3, tzinfo=UTC)
    rows = pd.DataFrame(
        [
            {"title": "TEST_ONLY HPG: Nghị quyết HĐQT số 13", "published_at": stamp},
            {"title": "TEST_ONLY Lịch nghỉ của thị trường", "published_at": stamp},
        ]
    )
    result = score_news(rows, load_settings().scoring, stamp)
    assert result.breakdown["items_eligible"] == 1
    assert result.score == 50
    assert result.breakdown["items"][0]["event_type"] == "governance"
    assert not _contains("Sửa lỗi hệ thống", "lỗ")
    assert _contains("Doanh nghiệp báo lỗ quý 3", "lỗ")


def test_refresh_flags_stale_ratio_fetch():
    settings = load_settings()
    stale = stale_period_issues("HPG", "ratio", "quarter", "2018-Q4", date(2026, 10, 10), settings)
    assert [issue.code for issue in stale] == ["FA_PERIOD_STALE"]
    fresh = stale_period_issues("HPG", "ratio", "quarter", "2026-Q2", date(2026, 10, 10), settings)
    assert fresh == []


# --- scoring-2.2.0: senior personnel and related-party events (headlines from VCI, 09-10/2026)


@pytest.mark.parametrize(
    ("title", "event"),
    [
        (
            "TCX: Thông báo thay đổi nhân sự - Bổ nhiệm Tổng Giám đốc (kèm Nghị quyết HĐQT)",
            "senior_personnel",
        ),
        (
            "MBB: Thông báo thay đổi nhân sự - Luân chuyển nhân sự cấp cao (kèm Nghị quyết HĐQT)",
            "senior_personnel",
        ),
        ("Ông Nguyễn Xuân Vũ được bầu làm Phó chủ tịch HĐQT SACOMBANK (STB)", "senior_personnel"),
        # Chief accountant: a personnel change, not board/CEO -> stays leadership.
        (
            "MWG: Thông báo thay đổi nhân sự - Bổ nhiệm Kế toán trưởng (kèm Nghị quyết HĐQT)",
            "leadership",
        ),
        # Role unknown: not guessed to be senior, stays unclassified.
        ("BSR: Thông báo thay đổi nhân sự (kèm Quyết định)", "other"),
        # A board role without a personnel change is not a personnel event.
        ("HPG: Con trai Chủ tịch HĐQT đăng ký mua 50 triệu cổ phiếu", "insider"),
        ("BID: CBTT về giao dịch với bên có liên quan - KEB Hana Bank", "related_party"),
        (
            "TCB: Nghị quyết HĐQT về việc phê duyệt giao dịch với TCBS là người có liên quan",
            "related_party",
        ),
        # Insider share trades of related persons stay insider.
        (
            "MBB: Báo cáo kết quả giao dịch cổ phiếu của người có liên quan đến người nội bộ "
            "Nguyễn Hải",
            "insider",
        ),
        # Routine business (no new keyword by decision): unchanged.
        ("VCB: Ký kết thỏa thuận hợp tác thanh toán LC", "other"),
    ],
)
def test_senior_personnel_and_related_party_events(title, event):
    from backend.app.analysis.news import classify_event

    events = load_settings().scoring["news"]["events"]
    assert classify_event(title, events)[0] == event


def test_new_event_types_score_by_the_existing_neutral_rule():
    from datetime import UTC, datetime

    from backend.app.analysis.news import score_news

    stamp = datetime(2026, 10, 10, 3, tzinfo=UTC)
    rows = pd.DataFrame(
        [
            {"title": "TEST_ONLY X: Bổ nhiệm Tổng Giám đốc", "published_at": stamp},
            {"title": "TEST_ONLY X: CBTT về giao dịch với bên có liên quan", "published_at": stamp},
        ]
    )
    news = load_settings().scoring["news"]
    result = score_news(rows, load_settings().scoring, stamp)
    items = {i["event_type"]: i for i in result.breakdown["items"]}
    assert set(items) == {"senior_personnel", "related_party"}
    for item in items.values():  # no tone word: neutral score at the event-neutral confidence
        assert item["eligible"] and item["direction"] == "neutral"
        assert item["sentiment_score"] == news["neutral_score"]
        assert item["confidence"] == news["event_neutral_confidence"]
    assert items["senior_personnel"]["matched_terms"]["event"] == ["bổ nhiệm", "tổng giám đốc"]
    assert result.score == 50
