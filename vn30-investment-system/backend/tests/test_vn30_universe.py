"""Point-in-time VN30 membership. SYNTHETIC tickers (TAA..TBD) and dates only."""

from datetime import date

import pytest

from backend.app.data.universe import (
    OBSERVED_SNAPSHOT,
    VERIFIED_HISTORY,
    UniverseError,
    members_at,
    membership,
    observations,
    parse_changes,
    rebuild,
    store,
)
from backend.app.db.session import initialize_database

CURRENT = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(30)]  # TAA..TBD
OBSERVED = date(2026, 10, 10)
HEADER = "period,effective_date,symbol_in,symbol_out,hose_notice_url,verified\n"
URL = "https://www.hsx.vn/SYNTHETIC"


def _csv(tmp_path, body):
    path = tmp_path / "vn30_changes.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_without_changes_file_only_observation_day_is_usable(tmp_path):
    engine = initialize_database(tmp_path / "u.sqlite3")
    cov = store(engine, CURRENT, OBSERVED, [], None, "SYNTHETIC")
    assert (cov.verified_from, cov.verified_to) == (None, None)  # no verified history
    found = membership(engine, OBSERVED)
    assert found.basis == OBSERVED_SNAPSHOT and found.symbols == set(CURRENT)
    with pytest.raises(UniverseError, match="không suy rổ"):
        members_at(engine, date(2026, 1, 5))


def test_each_observed_day_stays_valid_and_days_between_are_refused(tmp_path):
    engine = initialize_database(tmp_path / "u.sqlite3")
    later = date(2026, 10, 12)
    swapped = [*CURRENT[:-1], "ZZZ"]  # one change between the two observations
    store(engine, CURRENT, OBSERVED, [], None, "SYNTHETIC")
    store(engine, swapped, later, [], None, "SYNTHETIC")
    assert [o.observed_on for o in observations(engine)] == [OBSERVED, later]
    # The 10/10 run is not invalidated by observing 12/10 (no more 409 for 10/10).
    assert membership(engine, OBSERVED).symbols == set(CURRENT)
    assert membership(engine, later).symbols == set(swapped)
    with pytest.raises(UniverseError, match="2026-10-10, 2026-10-12"):
        membership(engine, date(2026, 10, 11))  # never inferred from either neighbour
    with pytest.raises(UniverseError, match="không suy rổ"):
        membership(engine, date(2026, 10, 13))  # nor carried forward after the last one
    # Re-observing the same day replaces that day only.
    store(engine, CURRENT, later, [], None, "SYNTHETIC")
    assert len(observations(engine)) == 2 and membership(engine, OBSERVED).symbols == set(CURRENT)


def test_rebuild_undoes_swaps_and_limits_verified_range(tmp_path):
    path = _csv(
        tmp_path,
        f"2026-H1,2026-08-03,TAA,ZZZ,{URL},true\n"  # TAA joined, ZZZ left
        f"2026-H1b,2026-02-02,,,{URL},true\n"  # review without changes
        f"2025-H2,2025-08-04,TAB,YYY,{URL},false\n",  # unverified: chain stops here
    )
    periods, digest = parse_changes(path)
    engine = initialize_database(tmp_path / "u.sqlite3")
    cov = store(engine, CURRENT, OBSERVED, periods, digest, "SYNTHETIC")
    assert cov.verified_from == date(2026, 2, 2)
    assert membership(engine, OBSERVED).basis == OBSERVED_SNAPSHOT
    found = membership(engine, date(2026, 9, 1))
    assert found.basis == VERIFIED_HISTORY and found.symbols == set(CURRENT)
    before = members_at(engine, date(2026, 5, 4))
    assert "TAA" not in before and "ZZZ" in before and len(before) == 30
    with pytest.raises(UniverseError):
        members_at(engine, date(2025, 10, 1))  # only reachable through unverified period
    old = members_at(engine, date(2025, 10, 1), verified_only=False)
    assert "YYY" not in old and "TAB" in old  # reconstructed, but flagged unverified


def test_gap_longer_than_one_review_breaks_verified_chain():
    from backend.app.data.universe import ReviewPeriod

    _, verified_from, notes = rebuild(
        CURRENT,
        OBSERVED,
        [ReviewPeriod("old", date(2025, 2, 3), verified=True)],  # 2025-H2, 2026-H1 missing
    )
    assert verified_from == OBSERVED
    assert any("thiếu một kỳ" in n for n in notes)


@pytest.mark.parametrize(
    "body, message",
    [
        ("2026-H1,03/08/2026,TAA,ZZZ,u,true\n", "YYYY-MM-DD"),
        ("2026-H1,2026-08-03,TAA,,https://x,true\n", "cả symbol_in và symbol_out"),
        ("2026-H1,2026-08-03,TAA,ZZZ,,true\n", "link thông báo HoSE"),
        ("2026-H1,2026-08-03,taa1234,ZZZ,https://x,true\n", "mã không hợp lệ"),
        ("2026-H1,2026-08-03,TAA,ZZZ,https://x,maybe\n", "true/false"),
    ],
)
def test_invalid_changes_rows_are_rejected_with_line_numbers(tmp_path, body, message):
    with pytest.raises(UniverseError, match=message):
        parse_changes(_csv(tmp_path, body))


def test_inconsistent_swap_is_rejected(tmp_path):
    periods, _ = parse_changes(_csv(tmp_path, f"2026-H1,2026-08-03,NEW,TAB,{URL},true\n"))
    with pytest.raises(UniverseError):
        rebuild(CURRENT, OBSERVED, periods)  # NEW not in basket / TAB still in basket
