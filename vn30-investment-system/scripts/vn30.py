"""VN30 point-in-time membership CLI.

python -m scripts.vn30 observe                 # today's list from the source
python -m scripts.vn30 import data/vn30_changes.csv
python -m scripts.vn30 status
python -m scripts.vn30 members --date 2026-03-02
python -m scripts.vn30 import-observations     # past data/universe-YYYY-MM-DD.json files
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from backend.app.core.config import PROJECT_ROOT
from backend.app.data.universe import UniverseError, coverage, members_at, membership, observations
from backend.app.db.locks import writer_lease
from backend.app.db.session import initialize_database
from backend.app.jobs.vn30 import import_cached_observations, refresh_membership

CHANGES = PROJECT_ROOT / "data" / "vn30_changes.csv"


def _rebuild(engine, changes: Path | None):
    return refresh_membership(engine, changes)


def _print_status(engine) -> None:
    cov = coverage(engine)
    if cov is None:
        print("Chưa có dữ liệu rổ VN30. Chạy: python -m scripts.vn30 observe")
        return
    members = sorted(members_at(engine, cov.observed_on))
    days = [o.observed_on.isoformat() for o in observations(engine)]
    print(f"Ngày quan sát mới nhất : {cov.observed_on}")
    print(f"OBSERVED_SNAPSHOT  : {', '.join(days) or 'không có'} (chỉ dùng cho đúng ngày đó)")
    history = f"{cov.verified_from} → {cov.verified_to}" if cov.verified_from else "chưa có"
    print(f"VERIFIED_HISTORY   : {history}")
    print(f"File thay đổi rổ   : {cov.changes_file_sha256 or 'chưa có (data/vn30_changes.csv)'}")
    print(f"Thành viên ({len(members)}): {' '.join(members)}")
    for note in cov.notes:
        print(f"Ghi chú            : {note}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.vn30")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("observe")
    imp = sub.add_parser("import")
    imp.add_argument("csv", type=Path, nargs="?", default=CHANGES)
    sub.add_parser("status")
    mem = sub.add_parser("members")
    mem.add_argument("--date", type=date.fromisoformat, required=True)
    mem.add_argument("--include-unverified", action="store_true")
    sub.add_parser("import-observations")
    args = parser.parse_args(argv)
    engine = initialize_database()
    try:
        if args.command == "observe":
            _rebuild(engine, CHANGES)
        elif args.command == "import":
            if not args.csv.exists():
                raise UniverseError(f"Không thấy file {args.csv}")
            if args.csv.resolve() != CHANGES.resolve():
                CHANGES.write_bytes(args.csv.read_bytes())
            _rebuild(engine, CHANGES)
        elif args.command == "import-observations":
            with writer_lease(engine, name="ingestion"):
                added = import_cached_observations(engine)
            print(f"Đã ghi OBSERVED_SNAPSHOT: {', '.join(map(str, added)) or 'không có ngày mới'}")
        elif args.command == "members":
            if args.include_unverified:
                members, basis = members_at(engine, args.date, False), "chưa xác minh"
            else:
                found = membership(engine, args.date)
                members, basis = found.symbols, found.basis
            print(f"{args.date} [{basis}]: {len(members)} mã: {' '.join(sorted(members))}")
            return 0
        _print_status(engine)
        return 0
    except UniverseError as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
