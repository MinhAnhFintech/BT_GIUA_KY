"""scoring-2.3.0 (rule_based_v4): abbreviations are expanded before keyword matching.

Headlines are written in the style of VCI company news (TEST_ONLY prefix where the wording is
constructed); no score is invented: the neutral rule of 2.2.0 is unchanged.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

import pandas as pd
import pytest

from backend.app.analysis.news import classify_event, normalize_title, score_news
from backend.app.core.config import load_settings

NEWS = load_settings().scoring["news"]
EVENTS = NEWS["events"]
ABBR = NEWS["abbreviations"]


def test_version_bumped_with_the_rule_change():
    assert load_settings().scoring["version"] == "scoring-2.3.0"
    assert NEWS["method"] == "rule_based_v4"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Bổ nhiệm Phó TGĐ", "bổ nhiệm phó tổng giám đốc"),
        ("Miễn nhiệm TV HĐQT", "miễn nhiệm thành viên hội đồng quản trị"),  # longest first
        ("Nghị quyết HĐQT", "nghị quyết hội đồng quản trị"),
        ("Bầu Trưởng BKS", "bầu trưởng ban kiểm soát"),
        ("Tài liệu họp ĐHĐCĐ thường niên", "tài liệu họp đại hội đồng cổ đông thường niên"),
        ("Bo nhiem TGD", "bo nhiem tổng giám đốc"),  # unaccented form
        ("Mã TGĐX và HĐQTV", "mã tgđx và hđqtv"),  # not whole words: untouched
    ],
)
def test_abbreviations_expand_as_whole_words(title, expected):
    assert normalize_title(title, ABBR) == expected


def test_decomposed_unicode_is_normalized_before_matching():
    decomposed = unicodedata.normalize("NFD", "Bổ nhiệm Tổng giám đốc")
    assert decomposed != "Bổ nhiệm Tổng giám đốc"
    assert classify_event(decomposed, EVENTS, ABBR)[0] == "senior_personnel"


@pytest.mark.parametrize(
    ("title", "before", "after"),
    [
        # The role was only abbreviated, so v3 saw a generic appointment.
        ("TEST_ONLY X: Bổ nhiệm Phó TGĐ", "leadership", "senior_personnel"),
        ("TEST_ONLY X: Miễn nhiệm TV HĐQT nhiệm kỳ 2023-2028", "leadership", "senior_personnel"),
        ("TEST_ONLY X: Ông A thôi giữ chức CT HĐQT, bầu ông B", "other", "senior_personnel"),
        # BKS is not a board/CEO role: stays a generic personnel change.
        ("TEST_ONLY X: Miễn nhiệm thành viên BKS", "leadership", "leadership"),
        # "kèm Nghị quyết HĐQT" names the issuer, not a role.
        ("TEST_ONLY X: Thay đổi nhân sự (kèm Nghị quyết HĐQT)", "governance", "governance"),
        ("TEST_ONLY X: Công bố BCTC quý 2/2026", "other", "earnings"),
    ],
)
def test_classification_before_and_after_normalization(title, before, after):
    assert classify_event(title, EVENTS)[0] == before  # same config, abbreviations not expanded
    assert classify_event(title, EVENTS, ABBR)[0] == after


def test_no_keyword_added_for_retirement_or_title_based_related_party():
    """Decision: normalization only. "nghỉ hưu" is not a change term, and a transaction
    between a bank and its subsidiary is not recognized from names (needs an ownership map,
    not a title rule); both are documented limitations."""
    assert classify_event("VCB: Phó TGĐ nghỉ hưu theo chế độ", EVENTS, ABBR)[0] == "other"
    title = "VCB: Giao dịch giữa VCB và Công ty TNHH Quản lý Quỹ Vietcombank (VCBF)"
    assert classify_event(title, EVENTS, ABBR)[0] != "related_party"


def test_config_terms_are_written_in_expanded_form():
    """A term spelled as an abbreviation would never match after expansion (dead rule)."""
    keys = {k.lower() for k in ABBR}
    terms = list(NEWS["positive_terms"]) + list(NEWS["negative_terms"])
    for cfg in EVENTS.values():
        terms += list(cfg.get("terms", [])) + list(cfg.get("requires_any", []))
    for term in terms:
        for key in keys:
            assert not re.search(rf"(?<!\w){re.escape(key)}(?!\w)", term.lower()), (term, key)
    for key, value in ABBR.items():
        assert value == unicodedata.normalize("NFC", value).lower() and key == key.lower()


def test_score_news_matches_on_normalized_text_and_keeps_the_source_title():
    stamp = datetime(2026, 10, 10, 3, tzinfo=UTC)
    rows = pd.DataFrame(
        [
            {"title": "TEST_ONLY X: Bổ nhiệm Phó TGĐ", "published_at": stamp},
            {"title": "TEST_ONLY X: Bổ nhiệm Tổng giám đốc", "published_at": stamp},
        ]
    )
    result = score_news(rows, load_settings().scoring, stamp)
    items = {i["title"]: i for i in result.breakdown["items"]}
    abbreviated = items["TEST_ONLY X: Bổ nhiệm Phó TGĐ"]
    assert abbreviated["event_type"] == "senior_personnel"
    assert abbreviated["normalized_title"] == "test_only x: bổ nhiệm phó tổng giám đốc"
    assert abbreviated["matched_terms"]["event"] == ["bổ nhiệm", "tổng giám đốc"]
    assert items["TEST_ONLY X: Bổ nhiệm Tổng giám đốc"]["normalized_title"] is None
    # Neutral rule unchanged: no tone word -> 50 at the event-neutral confidence.
    assert abbreviated["sentiment_score"] == NEWS["neutral_score"]
    assert result.score == 50
