"""Audited backtest CLI. Synthetic mode never reads or modifies the market DB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from backend.app.core.config import CONFIG_NAMES, load_settings


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Walk-forward backtest / mechanism check")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--relation", choices=["known", "random"], default="known")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--output", default="data/reviews/backtest.json")
    parser.add_argument("--pdf", action="store_true")
    args = parser.parse_args()
    settings = load_settings()
    request = {k: v for k, v in {"start_date": args.start, "end_date": args.end}.items() if v}
    if args.synthetic:
        from backend.app.backtest.synthetic import run_synthetic

        result = run_synthetic(settings, {**request, "relation": args.relation})
    else:
        from backend.app.backtest.engine import run_backtest

        result = run_backtest(request, settings)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.pdf:
        from backend.app.reports.pdf import create_report

        payload = {
            "as_of_date": result["end_date"],
            "config_hash": result["config_hash"],
            "data_hash": result["data_hash"],
            "config_versions": {k: settings.model_dump()[k]["version"] for k in CONFIG_NAMES},
            "backtest_result": result,
            "stocks": [],
        }
        result["pdf_path"] = str(create_report(payload, "backtest"))
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: result.get(k)
                for k in ("status", "dataset", "label", "seconds", "split", "pdf_path")
            },
            ensure_ascii=False,
        )
    )
    print("Evidence:", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
