"""Time one real refresh of the VN30 basket, split by request type.

  python -m scripts.refresh_profile [--full-check-hours N] [--symbols VCB,FPT]

Uses the same DataUpdater as the dashboard (writer lease, rate limit, persistence). Prints
seconds per stage (prices, news, period check, statement downloads, quality) and the
period-check mode per symbol, and writes data/reviews/refresh-profile-<time>.json (internal:
symbol-level timings only, no source values). ``--full-check-hours`` overrides
``sources.financial_full_check_hours`` for this run only (0 = full check of 8 statements).
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import UTC, datetime
from time import perf_counter

from backend.app.core.config import PROJECT_ROOT, load_settings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.refresh_profile")
    parser.add_argument("--full-check-hours", type=float, default=None)
    parser.add_argument("--symbols", default=None, help="comma list; default: VN30 selection")
    args = parser.parse_args(argv)
    from backend.app.data.updater import DataUpdater

    settings = load_settings().model_copy(deep=True)
    if args.full_check_hours is not None:
        settings.sources["financial_full_check_hours"] = args.full_check_hours
    symbols = (
        args.symbols.split(",") if args.symbols else [s.symbol for s in settings.universe.selected]
    )
    today = datetime.now(UTC).astimezone().date()
    started = perf_counter()
    result = DataUpdater(settings).refresh_all(symbols, today)
    wall = perf_counter() - started
    stages: collections.Counter = collections.Counter()
    modes: collections.Counter = collections.Counter()
    requests = 0
    failures = []
    for row in result["symbols"]:
        for name, seconds in row["timing"].items():
            stages["fundamentals_download" if name.startswith("fundamentals_") else name] += seconds
        probe = row["details"].get("financial_probe") or {}
        modes[probe.get("check_mode") or probe.get("status", "?")] += 1
        requests += probe.get("source_requests", 0)
        failures += [f"{row['symbol']}:{k}={v}" for k, v in row["stages"].items() if v != "OK"]
    total = sum(stages.values())
    labels = {
        "financial_probe": "kiểm tra kỳ báo cáo",
        "news": "tin",
        "prices": "giá",
        "quality": "kiểm tra chất lượng (SQLite, không gọi mạng)",
        "fundamentals_download": "tải BCTC (chỉ bảng đổi)",
    }
    print(
        f"Làm mới {len(symbols)} mã, financial_full_check_hours="
        f"{settings.sources['financial_full_check_hours']}: {wall:.1f} s"
    )
    for name, seconds in stages.most_common():
        print(f"  {labels.get(name, name):45s} {seconds:7.1f} s  {100 * seconds / total:5.1f}%")
    print(f"  chế độ kiểm tra kỳ: {dict(modes)}; request kiểm tra kỳ: {requests}")
    print(f"  lỗi: {failures or 'không'}")
    out = PROJECT_ROOT / "data" / "reviews" / f"refresh-profile-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "wall_seconds": round(wall, 1),
                "full_check_hours": settings.sources["financial_full_check_hours"],
                "sources_version": settings.sources["version"],
                "stage_seconds": {k: round(v, 1) for k, v in stages.items()},
                "check_modes": dict(modes),
                "period_check_requests": requests,
                "failures": failures,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"-> {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
