"""Resumable data refresh CLI.

python -m scripts.refresh --all              # every symbol of today's VN30 observation
python -m scripts.refresh --symbols FPT,HPG
python -m scripts.refresh --resume           # continue the last interrupted/failed run
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.app.core.config import load_settings
from backend.app.data import store
from backend.app.data.universe import coverage, members_at
from backend.app.data.updater import DataUpdater
from backend.app.db.locks import WriterBusyError
from backend.app.jobs.ingest import mark_stale_runs_interrupted, resumable_run, run_refresh


def _print(symbol, result, done, total):
    failed = {k: v for k, v in result["stages"].items() if v != "OK"}
    news = result["details"].get("news", {})
    ratio = result["details"].get("fundamentals_quarter_ratio", {})
    quality = result["details"].get("quality", {}).get("issues", [])
    print(
        f"[{done:>2}/{total}] {symbol}: {sum(result['timing'].values()):6.1f}s "
        f"ratio={ratio.get('latest_period')} news={news.get('status', '-')}"
        f"({news.get('records', '-')}) quality={','.join(quality) or 'OK'}"
        + (f" FAIL={failed}" if failed else ""),
        flush=True,
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.refresh")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true")
    group.add_argument("--symbols")
    group.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    engine = store.engine
    stale = mark_stale_runs_interrupted(engine)
    if stale:
        print(f"Đánh dấu {stale} lần chạy dở là interrupted")
    today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    resume_from = None
    if args.resume:
        previous = resumable_run(engine)
        if previous is None:
            print("Không có lần chạy nào cần tiếp tục.")
            return 0
        symbols, resume_from = previous.symbols, previous.id
        today = previous.as_of_date
        print(f"Tiếp tục run {previous.id[:8]} ({previous.status}, ngày {today})")
    elif args.all:
        if coverage(engine) is None:
            print("Chưa có rổ VN30. Chạy trước: python -m scripts.vn30 observe", file=sys.stderr)
            return 2
        symbols = sorted(members_at(engine, coverage(engine).observed_on))
    else:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    print(f"Ngày dữ liệu {today}; {len(symbols)} mã; config {load_settings().config_hash[:12]}")
    try:
        out = run_refresh(engine, DataUpdater(), symbols, today, resume_from, _print)
    except WriterBusyError as exc:
        print(f"Đang có tiến trình khác tải dữ liệu ({exc.owner}). Thử lại sau.", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("\nĐã dừng. Chạy lại với --resume để tiếp tục.", file=sys.stderr)
        return 130
    print(
        f"Hoàn tất run {out['run_id'][:8]}: {len(out['symbols'])} mã, bỏ qua {len(out['skipped'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
