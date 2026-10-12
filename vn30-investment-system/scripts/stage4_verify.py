"""Measure the real API workflow; evidence stays in the git-ignored data directory.

python -m scripts.stage4_verify --base-url http://127.0.0.1:8000
This writes real refresh/ranking runs. It never seeds or fabricates research data.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from backend.app.core.config import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--refresh-count", type=int, choices=range(0, 4), default=2)
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data/reviews/stage4-ops.json"
    )
    args = parser.parse_args()
    client = requests.Session()
    # Only GET is retryable: never duplicate a submitted mutation after a lost response.
    client.mount(
        "http://",
        HTTPAdapter(
            max_retries=Retry(
                total=3,
                backoff_factor=0.4,
                allowed_methods={"GET"},
                status_forcelist={502, 503, 504},
            )
        ),
    )
    root = args.base_url.rstrip("/")
    evidence = {"started_at": datetime.now().astimezone().isoformat(), "refreshes": []}
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), "utf-8")

    def get(path):
        response = client.get(root + path, timeout=40)
        response.raise_for_status()
        return response.json()

    def run(path, body=None):
        started = time.perf_counter()
        response = client.post(root + path, json=body or {}, timeout=40)
        response.raise_for_status()
        accepted = response.json()
        job_id = accepted["job_id"]
        seen = None
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline:
            job = get(f"/api/jobs/{job_id}")
            progress = job.get("progress")
            if progress != seen:
                print(path, job_id[:8], "progress", progress, "stage", job.get("stage"), flush=True)
                seen = progress
            if job["status"] not in {"pending", "running"}:
                if job["status"] != "completed":
                    raise RuntimeError(f"{path}: {job['status']} ({job.get('error')})")
                return job, time.perf_counter() - started
            time.sleep(2)
        raise TimeoutError("Verification job did not finish within one hour")

    health = get("/api/health")
    if health["data_mode"] != "real" or health["writer"] or health["active_jobs"]:
        raise RuntimeError("Verification requires an idle real-data server")
    evidence["config_hash"] = health["config_hash"]
    save()
    for iteration in range(1, args.refresh_count + 1):
        job, elapsed = run("/api/data/refresh", {"resume": False})
        rows = job["result"]["symbols"]
        summary = {
            "iteration": iteration,
            "job_id": job["job_id"],
            "wall_seconds": round(elapsed, 3),
            "timing": job["timing"],
            "symbols": len(rows),
            "unchanged_symbols": sum(
                row["details"].get("financial_probe", {}).get("status") == "UNCHANGED"
                for row in rows
            ),
            "cached_statements": sum(
                bool(detail.get("cached"))
                for row in rows
                for name, detail in row["details"].items()
                if name.startswith("fundamentals_")
            ),
            "failures": [
                {
                    "symbol": row["symbol"],
                    "stages": {
                        name: status for name, status in row["stages"].items() if status != "OK"
                    },
                }
                for row in rows
                if any(status != "OK" for status in row["stages"].values())
            ],
        }
        evidence["refreshes"].append(summary)
        save()
        print("Refresh measured:", json.dumps(summary, ensure_ascii=False), flush=True)
    observation, elapsed = run("/api/vn30/refresh")
    evidence["observation"] = {
        "job_id": observation["job_id"],
        "seconds": elapsed,
        "result": observation["result"],
    }
    save()
    analysis, elapsed = run("/api/runs")
    evidence["analysis"] = {"job_id": analysis["job_id"], "seconds": elapsed}
    ranking = get(f"/api/rankings?run_id={analysis['job_id']}")
    evidence["ranking"] = {
        "run_id": ranking["run_id"],
        "main": len(ranking["main_ranking"]),
        "secondary": len(ranking["secondary_ranking"]),
        "membership": ranking["membership"],
        "data_freshness": ranking["data_freshness"],
    }
    evidence["ranking_ms"] = []
    for _ in range(5):
        started = time.perf_counter()
        get("/api/rankings")
        evidence["ranking_ms"].append(round((time.perf_counter() - started) * 1000, 3))
    evidence["completed_at"] = datetime.now().astimezone().isoformat()
    save()
    print("Workflow complete; ranking:", evidence["ranking"], flush=True)
    print("API ranking ms:", evidence["ranking_ms"], flush=True)
    print("Evidence:", args.output, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
