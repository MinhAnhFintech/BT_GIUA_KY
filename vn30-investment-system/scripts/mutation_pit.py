"""Prove the look-ahead / point-in-time tests bite (stage 2, A5).

  python -m scripts.mutation_pit

Each mutation removes one real guard, runs its directly affected tests, expects them
to FAIL, then restores the file byte-for-byte (also on Ctrl+C). The complete guard
suite runs before and after mutations. Exit 1 if any mutation survives.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T = "backend/tests/"
GUARD_TESTS = [
    T + "test_walk_forward.py",
    T + "test_reports_backtest.py::test_fee_reduces_flat_market_return",
    T + "test_backtest_regressions.py::test_strict_replay_reads_only_vci_prices",
    T + "test_backtest_regressions.py::test_observed_roster_cannot_be_carried_to_next_rebalance",
    T + "test_ratio_latest_period.py::test_reader_rejects_period_after_analysis_date",
    T + "test_ratio_latest_period.py::test_reader_rejects_ratio_table_that_only_has_2018",
    T + "test_data_analysis.py::test_cached_vintages_do_not_leak_into_past",
    T + "test_data_analysis.py::test_price_source_filter_and_news_association_are_point_in_time",
    T + "test_schema.py::test_financial_revisions_preserved_and_filtered_by_availability",
    T + "test_schema.py::test_store_filters_financial_revision_by_availability",
    T + "test_backtest_regressions.py::"
    "test_verified_replay_executes_and_future_revision_cannot_change_initial_signal",
    T
    + "test_backtest_regressions.py::test_null_revision_cannot_resurrect_an_older_financial_value",
    T + "test_scoring_stage2.py::test_financials_published_after_as_of_are_excluded",
    T + "test_scoring_stage2.py::test_own_history_uses_only_quarters_before_each_cut",
    T + "test_scoring_stage2.py::test_scoring_and_backtest_read_only_the_configured_vci_source",
    T + "test_vn30_universe.py",
    T + "test_health.py::test_future_price_rejected",
    T + "test_scoring_stage2.py::"
    "test_news_fetched_after_cutoff_is_not_known_even_if_published_before",
    T + "test_api_workflow.py::test_fake_clock_open_session_is_not_scored_nor_charted",
    T + "test_api_workflow.py::"
    "test_fake_clock_stock_pdf_chart_stops_at_the_scored_session_with_unit_and_source",
]

MUTATIONS = [
    (
        "Walk-forward: học cả nhãn train chưa kết thúc",
        "backend/app/backtest/walk_forward.py",
        '    train = [p for p in periods if p["next_execution_date"] <= signal_day]\n',
        '    train = [p for p in periods if p["date"] < signal_day]\n',
    ),
    (
        "PARTIAL: cho mã thiếu chỉ tiêu vào panel",
        "backend/app/backtest/walk_forward.py",
        '        if row.get("status") != "COMPLETE" or any(\n',
        "        if False or any(\n",
    ),
    (
        "Backtest: bỏ lọc nguồn VCI của giá",
        "backend/app/backtest/engine.py",
        "                PriceBar.source == source,\n",
        "                PriceBar.source.is_not(None),\n",
    ),
    (
        "Backtest: bỏ ngưỡng thanh khoản",
        "backend/app/backtest/walk_forward.py",
        '            or row["average_daily_value_vnd"] < min_value\n',
        "            or False\n",
    ),
    (
        "Backtest: bỏ phí, thuế và trượt giá",
        "backend/app/backtest/engine.py",
        "    bars = defaultdict(dict)\n",
        "    buy_fee = sell_fee = sell_tax = slippage = 0\n    bars = defaultdict(dict)\n",
    ),
    (
        "Backtest: suy rổ tương lai từ ngày quan sát gần nhất",
        "backend/app/backtest/engine.py",
        "            seen = next((o for o in observations if o.observed_on == day), None)\n",
        "            seen = next((o for o in observations if o.observed_on <= day), None)\n",
    ),
    (
        "Báo cáo tài chính: bỏ lọc available_at <= known_at",
        "backend/app/data/store.py",
        "                FundamentalValue.available_at <= known_at,\n",
        "                FundamentalValue.available_at.is_not(None),\n",
    ),
    (
        "Giá: bỏ lọc available_at <= known_at (trong get_prices)",
        "backend/app/data/store.py",
        "            stmt = stmt.where(PriceBar.available_at <= known_at)\n"
        "        if source is not None:\n"
        "            stmt = stmt.where(PriceBar.source == _source_name(source))\n"
        "        bars = ",
        "            stmt = stmt.where(PriceBar.available_at.is_not(None))\n"
        "        if source is not None:\n"
        "            stmt = stmt.where(PriceBar.source == _source_name(source))\n"
        "        bars = ",
    ),
    (
        # Both guards: the association filter alone already enforces "known at cutoff".
        "Tin: coi tin tải sau cutoff là đã biết (bỏ cả 2 lọc thời điểm)",
        "backend/app/data/store.py",
        "                NewsItem.available_at <= cutoff,\n"
        "                NewsItem.published_at <= cutoff,\n"
        "                NewsItem.published_at >= cutoff - timedelta(days=days),\n"
        "            )\n"
        "        ).all()\n"
        "        associations = session.scalars(\n"
        "            select(SourceFetch).where(\n"
        '                SourceFetch.kind == "news_symbol",\n'
        "                SourceFetch.symbol.in_(symbols),\n"
        "                SourceFetch.fetched_at <= cutoff,\n",
        "                NewsItem.published_at <= cutoff,\n"
        "                NewsItem.published_at >= cutoff - timedelta(days=days),\n"
        "            )\n"
        "        ).all()\n"
        "        associations = session.scalars(\n"
        "            select(SourceFetch).where(\n"
        '                SourceFetch.kind == "news_symbol",\n'
        "                SourceFetch.symbol.in_(symbols),\n",
    ),
    (
        "FA: chấp nhận kỳ kết thúc sau ngày phân tích",
        "backend/app/analysis/fa.py",
        "    if end > as_of:\n",
        "    if False:\n",
    ),
    (
        "FA: lịch sử công ty dùng bảng chưa cắt (thấy quý tương lai)",
        "backend/app/analysis/fa.py",
        "        cut = {k: _truncate(v, past) for k, v in statements.items()}\n",
        "        cut = dict(statements)\n",
    ),
    (
        "Backtest: bỏ điều kiện BCTC đã công bố tại ngày tín hiệu",
        "backend/app/backtest/engine.py",
        "            and f.available_at <= cutoff\n            and f.published_at <= cutoff\n",
        "",
    ),
    (
        "VN30: dùng ảnh chụp rổ của ngày gần nhất trước đó (suy rổ từ snapshot)",
        "backend/app/data/universe.py",
        "        seen = session.scalar(select(Vn30Observation).where(Vn30Observation.observed_on"
        " == day))\n",
        "        seen = session.scalar(select(Vn30Observation).where(Vn30Observation.observed_on"
        " <= day).order_by(Vn30Observation.observed_on.desc()).limit(1))\n",
    ),
    (
        "VN30: trả lịch sử rổ ngoài khoảng VERIFIED_HISTORY",
        "backend/app/data/universe.py",
        "    if cov is not None and cov.verified_from and cov.verified_from <= day <= "
        "cov.verified_to:\n",
        "    if cov is not None:\n",
    ),
    (
        "Nguồn: chấm điểm đọc mọi nguồn (VCI + KBS)",
        "backend/app/data/store.py",
        "            stmt = stmt.where(FundamentalValue.source == _source_name(source))\n",
        "            pass\n",
    ),
    (
        "Giá: coi phiên đang mở (trước giờ đóng cửa) là phiên hoàn tất",
        "backend/app/analysis/service.py",
        "        if now_local.time() < close_time:\n",
        "        if False:\n",
    ),
    (
        "PDF: biểu đồ giá vẽ tới mốc cắt (gồm phiên chưa đóng cửa, chưa được chấm)",
        "backend/app/api/main.py",
        "            last = min(as_of, date.fromisoformat(str(session)[:10]))"
        " if session else as_of\n",
        "            last = as_of\n",
    ),
]


MUTATION_TESTS = [
    [T + "test_walk_forward.py::test_future_test_labels_cannot_choose_cap"],
    [T + "test_walk_forward.py::test_missing_values_never_become_zero_or_reweight"],
    [T + "test_backtest_regressions.py::test_strict_replay_reads_only_vci_prices"],
    [T + "test_walk_forward.py::test_illiquid_and_late_joiner_never_selected"],
    [T + "test_reports_backtest.py::test_fee_reduces_flat_market_return"],
    [T + "test_backtest_regressions.py::test_observed_roster_cannot_be_carried_to_next_rebalance"],
    [T + "test_schema.py::test_store_filters_financial_revision_by_availability"],
    [T + "test_data_analysis.py::test_cached_vintages_do_not_leak_into_past"],
    [
        T
        + "test_data_analysis.py::test_price_source_filter_and_news_association_are_point_in_time",
        T + "test_scoring_stage2.py::"
        "test_news_fetched_after_cutoff_is_not_known_even_if_published_before",
    ],
    [T + "test_ratio_latest_period.py::test_reader_rejects_period_after_analysis_date"],
    [T + "test_scoring_stage2.py::test_own_history_uses_only_quarters_before_each_cut"],
    [
        T + "test_backtest_regressions.py::"
        "test_verified_replay_executes_and_future_revision_cannot_change_initial_signal",
        T + "test_backtest_regressions.py::"
        "test_null_revision_cannot_resurrect_an_older_financial_value",
    ],
    [
        T + "test_vn30_universe.py::test_without_changes_file_only_observation_day_is_usable",
        T
        + "test_vn30_universe.py::test_each_observed_day_stays_valid_and_days_between_are_refused",
    ],
    [T + "test_vn30_universe.py::test_each_observed_day_stays_valid_and_days_between_are_refused"],
    [T + "test_scoring_stage2.py::test_scoring_and_backtest_read_only_the_configured_vci_source"],
    [T + "test_api_workflow.py::test_fake_clock_open_session_is_not_scored_nor_charted"],
    [
        T + "test_api_workflow.py::"
        "test_fake_clock_stock_pdf_chart_stops_at_the_scored_session_with_unit_and_source"
    ],
]


def run_tests(tests: list[str]) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header", *tests],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    summary = next(
        (line for line in reversed(done.stdout.splitlines()) if " in " in line), done.stdout[-200:]
    )
    failed = [
        line.split(" - ")[0] for line in done.stdout.splitlines() if line.startswith("FAILED")
    ]
    return done.returncode, summary + ("\n      " + "\n      ".join(failed) if failed else "")


def _exercise() -> int:
    if len(MUTATION_TESTS) != len(MUTATIONS):
        raise ValueError("Every mutation must have directly affected guard tests")
    code, summary = run_tests(GUARD_TESTS)
    print(f"Trước khi phá: {summary}")
    if code != 0:
        print("Bộ test chốt chặn phải xanh trước khi thử phá.")
        return 1
    survivors = 0
    for index, (label, file, old, new) in enumerate(MUTATIONS, start=1):
        path = ROOT / file
        original = path.read_bytes()
        text = original.decode("utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"  # Windows checkouts use CRLF
        old, new = old.replace("\n", newline), new.replace("\n", newline)
        if text.count(old) != 1:
            print(f"[{index}] {label}: KHÔNG ÁP DỤNG ĐƯỢC (đoạn mã không còn đúng)")
            survivors += 1
            continue
        try:
            path.write_text(text.replace(old, new), encoding="utf-8", newline="")
            code, summary = run_tests(MUTATION_TESTS[index - 1])
        finally:
            path.write_bytes(original)
        verdict = "ĐỎ ✓ (test bắt được)" if code != 0 else "XANH ✗ (lọt lưới)"
        survivors += code == 0
        print(f"[{index}] {label} ({file})\n    -> {verdict}: {summary}")
    code, summary = run_tests(GUARD_TESTS)
    print(f"Sau khi khôi phục: {summary}")
    print(f"Kết quả: {len(MUTATIONS) - survivors}/{len(MUTATIONS)} lần phá bị test bắt.")
    return 1 if survivors or code else 0


def main() -> int:
    """Run mutations in a disposable checkout; never expose broken guards to a live app."""
    global ROOT
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    original_root = ROOT
    with tempfile.TemporaryDirectory(prefix="vn30-mutation-") as folder:
        isolated = Path(folder)
        for name in ("backend", "config", "scripts"):
            shutil.copytree(
                original_root / name,
                isolated / name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        shutil.copy2(original_root / "pyproject.toml", isolated / "pyproject.toml")
        ROOT = isolated
        try:
            print("Mutation tests run in an isolated temporary checkout.")
            return _exercise()
        finally:
            ROOT = original_root


if __name__ == "__main__":
    sys.exit(main())
