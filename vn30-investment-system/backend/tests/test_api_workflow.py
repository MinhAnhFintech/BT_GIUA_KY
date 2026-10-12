"""Stage 3 API contract tests.

Business results come from the real pipeline (store -> load_inputs -> score_inputs -> DB)
on an isolated SQLite file seeded with SYNTHETIC rows (tickers TAA/TAB/TAC are not real).
Only configuration is narrowed (a one-indicator FA set) so a COMPLETE stock is reachable
with a few synthetic rows; nothing in the analysis is mocked.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api import main
from backend.app.api.schemas import ScoreRow
from backend.app.core.config import PROJECT_ROOT, SelectedStock, load_settings
from backend.app.db.models import AnalysisRun, Job, ReportArtifact, Run
from backend.app.db.session import initialize_database

AS_OF = date(2026, 8, 31)
TODAY = date(2026, 9, 1)
SYMBOLS = ("TAA", "TAB", "TAC")
# VN30 always has 30 members: 27 synthetic members without data complete the basket.
BASKET = [*SYMBOLS, *(f"TZ{i:02d}" for i in range(1, 28))]
BASE = "http://127.0.0.1:8000"


def _batch(records, fetched, tag):
    from backend.app.data.contracts import Provenance, ProviderBatch

    digest = hashlib.sha256(f"VCI:{tag}".encode()).hexdigest()
    return ProviderBatch(
        records, Provenance("vnstock/VCI", "SYNTHETIC", fetched, fetched.date(), digest)
    )


def _sessions(count, end):
    days, day = [], end
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return sorted(days)


def _seed(engine):
    """TAA, TAB: prices + ROE + news check (COMPLETE). TAC: prices only (no FA)."""
    from backend.app.data import store, universe

    for n, symbol in enumerate(SYMBOLS):
        for i, day in enumerate(_sessions(260, AS_OF)):
            close = 20 + n + 2 * math.sin(i / 9) + 0.01 * i
            bar = {
                "time": day.isoformat(),
                "open": close,
                "high": close + 0.5,
                "low": close - 0.5,
                "close": round(close, 3),
                "volume": 10**6 + 2 * 10**5 * math.sin(i / 7),
            }
            known = datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=9)
            store.save_prices(symbol, _batch([bar], known, f"{symbol}{day}"))
        if symbol != "TAC":
            roe = {"item": "ROE (%)", "item_en": "ROE (%)", "unit": "ratio", "statement": "ratio"}
            values = {"2025-Q2": 0.10, "2025-Q3": 0.11, "2025-Q4": 0.12, "2026-Q1": 0.13}
            values["2026-Q2"] = 0.15 + n / 100
            store.save_fundamentals(
                symbol, _batch([{**roe, **values}], datetime(2026, 8, 14, tzinfo=UTC), symbol)
            )
        store.save_news_check(
            symbol, _batch([], datetime(2026, 8, 30, 3, tzinfo=UTC), f"news{symbol}"), "NO_NEWS"
        )
    universe.store(engine, BASKET, AS_OF, [], None, "SYNTHETIC")


def _settings():
    settings = load_settings().model_copy(deep=True)
    settings.sector_metrics["sets"]["roe_only"] = {
        "reason": "TEST_ONLY",
        "metrics": {
            "roe": dict(
                weight=1, lower=0, upper=0.4, direction="higher", unit="ratio", own_history=False
            )
        },
    }
    settings.sector_metrics["sector_sets"]["technology"] = "roe_only"
    settings.universe.selected = [SelectedStock(symbol=s, sector="technology") for s in SYMBOLS]
    return settings


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory):
    """Seed once per module; each test works on its own copy of the file."""
    from backend.app.data import store

    path = tmp_path_factory.mktemp("template") / "api.sqlite3"
    engine = initialize_database(path)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "engine", engine)
        _seed(engine)
    engine.dispose()  # closing the last connection checkpoints the WAL into the file
    return path


@pytest.fixture
def api(tmp_path, monkeypatch, seeded_template):
    import shutil

    from backend.app.data import store
    from backend.app.reports import pdf

    for suffix in ("", "-wal"):
        source = seeded_template.with_name(seeded_template.name + suffix)
        if source.exists():
            shutil.copy(source, tmp_path / ("api.sqlite3" + suffix))
    engine = initialize_database(tmp_path / "api.sqlite3")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(pdf, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(main, "today", lambda: TODAY)
    settings = _settings()
    monkeypatch.setattr(main, "load_settings", lambda: settings)
    return TestClient(main.app, base_url=BASE)


def _run(client, **body) -> str:
    response = client.post("/api/runs", json={"as_of_date": AS_OF.isoformat(), **body})
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def _error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"} and body["error"]["code"] == code, body
    return body["error"]


# --- end-to-end on the real pipeline ----------------------------------------------------------


def test_run_ranking_and_stock_endpoints_from_the_real_pipeline(api):
    run_id = _run(api, symbols=["TAA", "TAC"])
    status = api.get(f"/api/runs/{run_id}/status").json()
    assert status["status"] == "completed" and status["progress"] == 1.0
    assert status["created_at"].endswith("+07:00")

    ranking = api.get("/api/rankings", params={"run_id": run_id})
    assert ranking.status_code == 200 and len(ranking.content) < 200_000
    body = ranking.json()
    assert body["timezone"] == "Asia/Ho_Chi_Minh" and body["known_at"].endswith("+07:00")
    assert "stocks" not in body
    assert body["peer_universe"] == sorted(BASKET)  # FA peers: whole verified basket
    [taa] = body["main_ranking"]
    assert taa["symbol"] == "TAA" and taa["status"] == "COMPLETE" and taa["total_score"] > 0
    assert taa["source"] == "vnstock/VCI"
    assert taa["price_as_of"] == AS_OF.isoformat()
    assert taa["financials_period"] == "2026-06-30"
    assert taa["news_cutoff"] == body["known_at"]
    [tac] = body["secondary_ranking"]
    assert tac["total_score"] is None and tac["reasons"]  # never a number without a reason
    fresh = body["data_freshness"]
    assert fresh["price_session_latest"] == AS_OF.isoformat()
    assert fresh["financial_period_latest"] == "2026-06-30"
    assert fresh["news_checked_latest"].endswith("+07:00")
    assert body["disclaimer"] and body["data_hash"] and body["result_hash"]

    analysis = api.get("/api/stocks/TAA/analysis", params={"run_id": run_id}).json()
    assert analysis["breakdown"]["FA"]["detail"]["roe"]["value"] == 0.15
    assert "fundamentals" not in analysis and "prices" not in analysis
    ids = analysis["provenance"]["fundamental_ids"]
    assert ids["count"] == 5 and len(ids["sha256"]) == 64  # summary by default
    full = api.get("/api/stocks/TAA/analysis", params={"run_id": run_id, "include_ids": True})
    assert len(full.json()["provenance"]["fundamental_ids"]) == 5
    _error(api.get("/api/stocks/TAB/analysis", params={"run_id": run_id}), 404, "STOCK_NOT_IN_RUN")

    financials = api.get("/api/stocks/TAA/financials", params={"run_id": run_id, "limit": 2})
    payload = financials.json()
    assert payload["page"] == {"limit": 2, "offset": 0, "total": 5, "next_offset": 2}
    assert payload["items"][0]["metric"] == "ROE (%)" and payload["items"][0]["value"] == 0.15

    news = api.get("/api/stocks/TAA/news", params={"run_id": run_id}).json()
    assert news["status"] == "COMPLETE" and news["score"] == 50.0 and "NO_NEWS" in news["flags"]

    prices = api.get("/api/stocks/TAA/prices", params={"run_id": run_id}).json()
    assert prices["bars"][-1]["time"].startswith(AS_OF.isoformat())
    assert prices["price_unit"].startswith("nghìn VND") and prices["source"] == "vnstock/VCI"

    sens = api.get(f"/api/runs/{run_id}/sensitivity").json()
    assert sens["run_id"] == run_id and "note" in sens

    logs = api.get("/api/logs", params={"kind": "analysis"}).json()
    stages = logs["items"][0]["seconds_by_stage"]
    assert {"load_and_fa_inputs", "ta_news_composite", "persist"} <= set(stages)


def test_runs_are_paginated(api):
    _run(api, symbols=["TAA"])
    _run(api, symbols=["TAB"])
    first = api.get("/api/runs", params={"limit": 1}).json()
    assert first["page"] == {"limit": 1, "offset": 0, "total": 2, "next_offset": 1}
    second = api.get("/api/runs", params={"limit": 1, "offset": 1}).json()
    assert second["page"]["next_offset"] is None
    assert first["items"][0]["run_id"] != second["items"][0]["run_id"]


def test_pdf_reports_are_async_jobs_with_timings_and_safe_download(api):
    run_id = _run(api, symbols=["TAA"])
    accepted = api.post("/api/reports/stock/TAA", json={"run_id": run_id})
    assert accepted.status_code == 202 and accepted.json()["kind"] == "report"
    job = api.get(accepted.json()["status_url"]).json()
    assert job["status"] == "completed", job
    download = api.get(job["result"]["download_url"])
    assert download.status_code == 200 and download.content.startswith(b"%PDF")
    logs = api.get("/api/logs", params={"kind": "report"}).json()["items"][0]
    assert "pdf_stock" in logs["seconds_by_stage"]
    listed = api.get("/api/reports").json()
    assert listed["page"]["total"] == 1 and listed["items"][0]["file_sha256"]


# --- standard errors --------------------------------------------------------------------------


def test_errors_use_one_envelope_with_stable_codes(api):
    _error(api.get("/api/nope"), 404, "NOT_FOUND")
    _error(api.post("/api/runs", json={"symbols": []}), 422, "VALIDATION_ERROR")
    _error(api.post("/api/runs", json={"unknown": 1}), 422, "VALIDATION_ERROR")
    _error(api.post("/api/runs", json={"as_of_date": "2099-01-01"}), 422, "INVALID_DATE")
    error = _error(
        api.post("/api/runs", json={"as_of_date": AS_OF.isoformat(), "symbols": ["FPT"]}),
        422,
        "SYMBOL_NOT_IN_VN30",
    )
    assert error["details"]["symbols"] == ["FPT"]
    _error(api.post("/api/runs", json={"as_of_date": "2026-08-01"}), 409, "MEMBERSHIP_UNVERIFIED")
    _error(
        api.post("/api/runs", json={"as_of_date": AS_OF.isoformat(), "config_version": "old-1"}),
        409,
        "CONFIG_VERSION_MISMATCH",
    )
    missing = "00000000-0000-0000-0000-000000000000"
    _error(api.get(f"/api/runs/{missing}/status"), 404, "RUN_NOT_FOUND")
    _error(api.get("/api/rankings", params={"run_id": missing}), 404, "RUN_NOT_FOUND")
    _error(api.get("/api/rankings"), 404, "RUN_NOT_FOUND")
    _error(api.get("/api/runs/not-a-uuid/status"), 422, "VALIDATION_ERROR")
    # Stage 5 replaced the 501 placeholder; its errors use the same envelope.
    _error(api.get("/api/documents", params={"q": '""'}), 422, "EMPTY_QUERY")
    _error(api.get("/api/documents/999"), 404, "DOCUMENT_NOT_FOUND")
    _error(api.get("/api/jobs/missing"), 404, "JOB_NOT_FOUND")


def test_config_version_accepts_current_versions_and_hash_prefix(api):
    settings = main.load_settings()
    for version in (settings.scoring["version"], settings.config_hash[:8]):
        run_id = _run(api, symbols=["TAA"], config_version=version)
        assert api.get(f"/api/runs/{run_id}/status").json()["status"] == "completed"


def test_stored_score_without_status_or_reason_is_never_returned(api):
    bad = {"rank": 1, "symbol": "TAA", "sector": "technology", "status": "PARTIAL_ANALYSIS"}
    with pytest.raises(ValueError):
        ScoreRow(**bad, total_score=55.0, reasons=["x"])  # partial with a number
    with pytest.raises(ValueError):
        ScoreRow(**bad, total_score=None, reasons=[])  # partial without a reason
    with pytest.raises(ValueError):
        ScoreRow(**{**bad, "status": "COMPLETE"}, total_score=60.0)  # complete, parts missing
    run_id = _run(api, symbols=["TAA", "TAC"])
    with Session(main.engine) as session:
        job = session.get(Job, run_id)
        result = json.loads(json.dumps(job.result))
        result["secondary_ranking"][0]["total_score"] = 42.0  # tampered stored payload
        job.result = result
        session.commit()
    error = _error(
        api.get("/api/rankings", params={"run_id": run_id}), 500, "RESPONSE_CONTRACT_VIOLATION"
    )
    assert "42" not in json.dumps(error)


# --- jobs: cancel, restart, concurrency -------------------------------------------------------


def _job(status="running", kind="analysis", job_id="11111111-1111-1111-1111-111111111111"):
    with Session(main.engine) as session:
        session.add(
            Job(
                id=job_id,
                kind=kind,
                status=status,
                created_at=datetime(2026, 9, 1, tzinfo=UTC),
                timing={},
                cancel_requested=False,
            )
        )
        session.commit()
    return job_id


def test_cancel_pending_running_and_finished_jobs(api):
    pending = _job("pending", kind="backtest", job_id="b")
    assert api.post(f"/api/jobs/{pending}/cancel").json()["status"] == "cancelled"
    _error(api.post(f"/api/jobs/{pending}/cancel"), 409, "JOB_NOT_CANCELLABLE")
    backtest = _job("running", kind="backtest", job_id="c")
    _error(api.post(f"/api/jobs/{backtest}/cancel"), 409, "CANCEL_NOT_SUPPORTED")
    run_id = _job("running")
    response = api.post(f"/api/runs/{run_id}/cancel")
    assert response.status_code == 202 and response.json()["status"] == "cancel_requested"
    assert api.get(f"/api/runs/{run_id}/status").json()["cancel_requested"] is True


def test_running_analysis_stops_at_the_next_symbol_and_persists_nothing(api):
    run_id = "22222222-2222-2222-2222-222222222222"
    main.schedule(
        "analysis",
        BackgroundTasks(),
        lambda control: main.analyze(control, run_id, ["TAA"], BASKET, AS_OF),
        run_id,
    )
    with Session(main.engine) as session:
        session.get(Job, run_id).cancel_requested = True  # user pressed cancel meanwhile
        session.commit()
    main.execute(run_id, lambda control: main.analyze(control, run_id, ["TAA"], BASKET, AS_OF))
    status = api.get(f"/api/runs/{run_id}/status").json()
    assert status["status"] == "cancelled" and status["error"] == "CANCELLED"
    with Session(main.engine) as session:
        assert session.get(Run, run_id).status == "cancelled"
        assert session.get(AnalysisRun, run_id) is None  # nothing half-written
    _error(api.get("/api/rankings", params={"run_id": run_id}), 409, "RUN_NOT_COMPLETED")


def test_restart_marks_unfinished_jobs_and_runs_interrupted(api):
    run_id = _job("running")
    with Session(main.engine) as session:
        session.add(
            Run(
                id=run_id,
                kind="analysis",
                as_of_date=AS_OF,
                symbols=["TAA"],
                status="running",
                progress=0.5,
                config_hash="x",
                started_at=datetime(2026, 9, 1, tzinfo=UTC),
            )
        )
        session.commit()
    with TestClient(main.app, base_url=BASE) as client:  # lifespan = process start
        status = client.get(f"/api/runs/{run_id}/status").json()
    assert status["status"] == "interrupted" and status["error"] == "INTERRUPTED_ON_RESTART"
    with Session(main.engine) as session:
        assert session.get(Run, run_id).status == "interrupted"


def test_second_job_of_a_kind_gets_409_over_http(api):
    _job("running")
    errors = [api.post("/api/runs", json={"as_of_date": AS_OF.isoformat()}) for _ in range(3)]
    for response in errors:
        assert _error(response, 409, "JOB_ALREADY_RUNNING")["details"]["kind"] == "analysis"


@pytest.mark.parametrize("process_lock", [True, False])
def test_parallel_scheduling_starts_exactly_one_job_without_integrity_errors(
    api, monkeypatch, process_lock
):
    """Threads race to schedule; without the in-process lock (two API processes) the
    partial unique index still lets exactly one through, and the loser gets a clean 409."""
    if not process_lock:

        class NoLock:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        monkeypatch.setattr(main, "job_lock", NoLock())
    barrier = threading.Barrier(8)
    outcomes: list[str] = []

    def attempt():
        barrier.wait()
        try:
            main.schedule("analysis", BackgroundTasks(), lambda control: {})
            outcomes.append("accepted")
        except main.ApiError as exc:
            outcomes.append(exc.code)
        except Exception as exc:  # an IntegrityError leaking would land here
            outcomes.append(type(exc).__name__)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["JOB_ALREADY_RUNNING"] * 7 + ["accepted"]
    with Session(main.engine) as session:
        assert len(session.scalars(select(Job).where(Job.status == "pending")).all()) == 1


# --- security ---------------------------------------------------------------------------------


def test_only_local_host_headers_and_dashboard_origin_are_accepted(api):
    evil = TestClient(main.app, base_url="http://evil.example").get("/api/health")
    _error(evil, 400, "INVALID_HOST")
    allowed = api.options(
        "/api/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = api.options(
        "/api/health",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers
    put = api.options(
        "/api/runs",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"},
    )
    assert put.status_code == 400


HEADER = "period,effective_date,symbol_in,symbol_out,hose_notice_url,verified\n"


def test_changes_csv_is_validated_before_anything_is_written(api, tmp_path, monkeypatch):
    from backend.app.jobs import vn30

    target = tmp_path / "data" / "vn30_changes.csv"
    monkeypatch.setattr(vn30, "CHANGES", target)

    def post(content: bytes, content_type="text/csv"):
        return api.post(
            "/api/vn30/changes", content=content, headers={"Content-Type": content_type}
        )

    _error(post(b"a,b", "application/json"), 415, "UNSUPPORTED_MEDIA_TYPE")
    _error(post(b"x" * (main.CSV_MAX_BYTES + 1)), 413, "PAYLOAD_TOO_LARGE")
    _error(post("tiêu đề".encode("utf-16")), 422, "INVALID_CSV")
    injection = HEADER + '2026-H1,2026-02-02,=HYPERLINK("x"),TAC,https://hsx.vn/a,true\n'
    error = _error(post(injection.encode()), 422, "INVALID_CSV")
    assert error["details"]["line"] == 2
    _error(
        post((HEADER + "2026-H1,not-a-date,TAD,TAC,https://hsx.vn/a,true\n").encode()),
        422,
        "INVALID_CSV",
    )
    assert not target.exists()  # a rejected upload never replaces the stored file


def test_report_download_cannot_escape_the_reports_folder(api, tmp_path):
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"%PDF secret")
    (tmp_path / "reports_out").mkdir(exist_ok=True)
    # Encoded traversal is decoded by the router into another path: no route, no file.
    escaped = api.get("/api/reports/..%2Fsecret.pdf/download")
    _error(escaped, 404, "NOT_FOUND")
    _error(api.get("/api/reports/not-a-uuid/download"), 422, "VALIDATION_ERROR")
    run_id = _run(api, symbols=["TAA"])
    report_id = "33333333-3333-3333-3333-333333333333"
    with Session(main.engine) as session:
        session.add(
            ReportArtifact(
                id=report_id,
                analysis_run_id=run_id,
                kind="stock",
                created_at=datetime.now(UTC),
                relative_path="../secret.pdf",
                file_sha256="0" * 64,
            )
        )
        session.commit()
    response = api.get(f"/api/reports/{report_id}/download")
    _error(response, 404, "REPORT_NOT_FOUND")
    assert b"secret" not in response.content


# --- contracts & versions ---------------------------------------------------------------------


CONTRACT = PROJECT_ROOT / "backend" / "tests" / "contracts" / "openapi_contract.json"


def test_openapi_matches_the_committed_contract():
    """Regenerate deliberately with: python -m scripts.export_openapi --write"""
    from scripts.export_openapi import contract

    assert contract(main.app.openapi()) == json.loads(CONTRACT.read_text(encoding="utf-8"))


def test_dashboard_types_are_generated_from_the_current_api():
    """frontend/src/api/schema.d.ts is generated from frontend/openapi.json (npm run gen:api);
    that file must be the live spec, so TypeScript types cannot drift from the API."""
    from scripts.export_openapi import FRONTEND_SPEC, full_spec

    assert FRONTEND_SPEC.read_text(encoding="utf-8") == full_spec(main.app.openapi())


def test_every_error_response_uses_the_error_envelope():
    spec = main.app.openapi()
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            for status, response in operation["responses"].items():
                if int(status) >= 400 and status != "422":
                    schema = response["content"]["application/json"]["schema"]
                    assert schema["$ref"].endswith("/ErrorResponse"), (method, path, status)


def test_scoring_changelog_lists_every_version_in_force():
    text = (PROJECT_ROOT / "docs" / "CHANGELOG_SCORING.md").read_text(encoding="utf-8")
    for version in main.config_versions(load_settings()).values():
        assert version in text, version


# --- backtests (validation before any job) ----------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"sell_fee": 0.7, "sell_tax": 0.4},
        {"end_date": "2026-10-10"},
        {"start_date": "2026-09-01"},
        {"top_n": 31},
        {"rebalance": "daily"},
        {"execution": "same_day"},
    ],
)
def test_invalid_backtest_requests_rejected_before_job(api, body):
    _error(api.post("/api/backtests", json=body), 422, "VALIDATION_ERROR")
    assert api.get("/api/health").json()["active_jobs"] == []


def test_backtest_uses_config_defaults_and_selection(api, monkeypatch):
    from backend.app.backtest import engine as backtest_engine

    captured = {}

    def run(request, settings, control=None):
        captured.update(request)
        return {"status": "TEST_ONLY"}

    monkeypatch.setattr(backtest_engine, "run_backtest", run)
    response = api.post("/api/backtests", json={"rebalance": "quarterly", "top_n": 2})
    assert response.status_code == 202
    assert captured["symbols"] == sorted(SYMBOLS) and captured["rebalance"] == "quarterly"
    job = api.get(f"/api/backtests/{response.json()['job_id']}").json()
    assert job["status"] == "completed"
    _error(api.get("/api/backtests/missing"), 404, "JOB_NOT_FOUND")


def test_synthetic_backtest_and_async_pdf_use_actual_engine(api, monkeypatch):
    from backend.app.db import session as database

    monkeypatch.setattr(database, "initialize_database", lambda: main.engine)
    response = api.post("/api/backtests", json={"dataset": "synthetic"})
    assert response.status_code == 202
    job = api.get(f"/api/backtests/{response.json()['job_id']}").json()
    assert job["status"] == "completed", job
    result = job["result"]
    assert result["dataset"] == "SYNTHETIC" and result["status"] == "COMPLETE"
    assert result["walk_forward"]["FA_TA"]["decisions"]
    run_id = result["backtest_run_id"]
    pdf = api.post(f"/api/backtests/{run_id}/report")
    assert pdf.status_code == 202
    rendered = api.get(f"/api/jobs/{pdf.json()['job_id']}").json()
    assert rendered["status"] == "completed", rendered
    download = api.get(rendered["result"]["download_url"])
    assert download.status_code == 200 and download.content.startswith(b"%PDF")
    _error(
        api.post("/api/backtests", json={"dataset": "synthetic", "mode": "S_full"}),
        422,
        "VALIDATION_ERROR",
    )


def test_extra_hosts_are_configurable_for_docker_or_a_machine_name(api, monkeypatch):
    named = TestClient(main.app, base_url="http://vn30-box:8000")
    _error(named.get("/api/health"), 400, "INVALID_HOST")
    monkeypatch.setenv("VN30_ALLOWED_HOSTS", "vn30-box, host.docker.internal")
    assert named.get("/api/health").status_code == 200
    docker = TestClient(main.app, base_url="http://host.docker.internal:8000")
    assert docker.get("/api/health").status_code == 200
    _error(
        TestClient(main.app, base_url="http://evil.example").get("/api/health"), 400, "INVALID_HOST"
    )


def test_runs_stored_before_stage_3_are_listed_as_legacy_and_never_served(api):
    run_id = _run(api, symbols=["TAA"])
    legacy = "44444444-4444-4444-4444-444444444444"
    with Session(main.engine) as session:
        session.add(
            Job(
                id=legacy,
                kind="analysis",
                status="completed",
                created_at=datetime(2026, 9, 2, tzinfo=UTC),  # newer than the real run
                timing={},
                cancel_requested=False,
                result={"as_of_date": "2026-08-31", "main_ranking": [], "stocks": []},
            )
        )
        session.commit()
    formats = {r["run_id"]: r["format"] for r in api.get("/api/runs").json()["items"]}
    assert formats == {legacy: "legacy", run_id: "v3"}
    _error(api.get("/api/rankings", params={"run_id": legacy}), 409, "RUN_FORMAT_LEGACY")
    assert api.get("/api/rankings").json()["run_id"] == run_id  # default skips legacy


def test_a_queued_writer_job_blocks_other_writers(api):
    _job("pending", kind="refresh", job_id="r")
    error = _error(api.post("/api/vn30/refresh"), 409, "WRITER_BUSY")
    assert error["details"] == {"job_id": "r", "kind": "refresh"}
    _error(api.post("/api/data/refresh", json={}), 409, "WRITER_BUSY")


def test_stored_payload_is_slim_and_full_ids_stay_traceable(api):
    run_id = _run(api, symbols=["TAA"])
    with Session(main.engine) as session:
        stored = session.get(Job, run_id).result
        record = session.get(AnalysisRun, run_id)
        full = record.input_record_ids["TAA"]["fundamental_ids"]
    stock = next(s for s in stored["stocks"] if s["symbol"] == "TAA")
    assert "fundamentals" not in stock and stock["latest_financial_period"] == "2026-06-30"
    summary = stock["provenance"]["fundamental_ids"]
    assert summary["count"] == len(full) == 5
    assert summary["sha256"] == hashlib.sha256(json.dumps(sorted(full)).encode()).hexdigest()


def test_an_older_observed_day_stays_runnable_after_a_new_observation(api):
    from backend.app.data import universe

    universe.store(main.engine, BASKET, TODAY, [], None, "SYNTHETIC")  # observe a later day
    run_id = _run(api, symbols=["TAA"])  # AS_OF (31/08) was observed earlier: still valid
    body = api.get("/api/rankings", params={"run_id": run_id}).json()
    assert body["membership"] == {
        "basis": "OBSERVED_SNAPSHOT",
        "day": "2026-08-31",
        "source": "SYNTHETIC",
    }
    members = api.get("/api/vn30/constituents", params={"date": AS_OF.isoformat()}).json()
    assert members["verified"] and members["basis"] == "OBSERVED_SNAPSHOT"
    assert members["coverage"]["observed_days"] == ["2026-08-31", "2026-09-01"]
    assert {m["effective_from"] for m in members["members"]} == {"2026-08-31"}
    gap = _error(
        api.post("/api/runs", json={"as_of_date": "2026-08-30"}), 409, "MEMBERSHIP_UNVERIFIED"
    )
    assert "không suy rổ" in gap["details"]["reason"]


def test_freshness_states_latest_price_session_against_the_analysis_date(api):
    from backend.app.api.main import price_note

    run_id = _run(api, symbols=["TAA"])
    fresh = api.get("/api/rankings", params={"run_id": run_id}).json()["data_freshness"]
    assert fresh["as_of_date"] == AS_OF.isoformat() and fresh["price_note"]
    assert price_note(date(2026, 10, 12), date(2026, 10, 9)) == (
        "Ngày phân tích 12/10/2026; giá mới nhất: phiên 09/10/2026 "
        "(chưa có dữ liệu phiên 12/10/2026 tại mốc cắt)"
    )
    assert "cuối tuần" in price_note(date(2026, 10, 11), date(2026, 10, 9))
    assert "đúng ngày phân tích" in price_note(date(2026, 10, 9), date(2026, 10, 9))


def test_demo_mode_runs_the_whole_flow_on_synthetic_data_only(api, tmp_path, monkeypatch):
    from backend.app.core import config, mode
    from backend.app.data import store
    from backend.app.jobs import vn30

    monkeypatch.setenv("VN30_DEMO_DB_PATH", str(tmp_path / "demo.sqlite3"))
    monkeypatch.setenv("VN30_DB_PATH", str(tmp_path / "api.sqlite3"))  # the fixture's copy
    monkeypatch.setattr(main, "load_settings", config.load_settings)
    monkeypatch.setattr(vn30, "today", lambda: TODAY)
    real_engine = main.engine
    assert api.get("/api/mode").json()["mode"] == "real"
    _job("pending", kind="backtest", job_id="busy")
    _error(api.post("/api/mode", json={"mode": "demo"}), 409, "JOB_ACTIVE")
    api.post("/api/jobs/busy/cancel")
    try:
        body = api.post("/api/mode", json={"mode": "demo"}).json()
        assert body["mode"] == "demo" and body["provider_source"] == "SYNTHETIC"
        assert body["database"] == "demo.sqlite3" and "SYNTHETIC" in body["label"]
        assert main.engine is store.engine and main.engine is not real_engine
        assert api.get("/api/health").json()["data_mode"] == "demo"
        assert api.post("/api/data/refresh", json={}).status_code == 202
        assert api.post("/api/vn30/refresh").status_code == 202
        basket = api.get("/api/vn30/constituents", params={"date": TODAY.isoformat()}).json()
        assert basket["basis"] == "OBSERVED_SNAPSHOT" and len(basket["members"]) == 30
        assert {m["source"] for m in basket["members"]} == {"SYNTHETIC/demo"}
        run = api.post("/api/runs", json={"as_of_date": TODAY.isoformat(), "symbols": ["DMA"]})
        assert run.status_code == 202, run.text
        ranking = api.get("/api/rankings", params={"run_id": run.json()["run_id"]}).json()
        assert ranking["membership"]["source"] == "SYNTHETIC/demo"
        assert len(ranking["peer_universe"]) == 30
        assert all(s.startswith(("DM", "DN")) for s in ranking["peer_universe"])
    finally:
        assert api.post("/api/mode", json={"mode": "real"}).json()["mode"] == "real"
    assert mode.current() == "real"
    real = api.get("/api/vn30/constituents", params={"date": AS_OF.isoformat()}).json()
    assert "TAA" in {m["symbol"] for m in real["members"]}  # back on the research DB


def test_chart_of_a_run_stops_at_the_scored_session_and_carries_indicators(api):
    run_id = _run(api, symbols=["TAA"])
    scored = api.get("/api/stocks/TAA/analysis", params={"run_id": run_id}).json()["last_price"]
    body = api.get("/api/stocks/TAA/prices", params={"run_id": run_id, "indicators": "true"}).json()
    last_bar = max(str(b["time"])[:10] for b in body["bars"])
    assert last_bar <= scored["session"][:10]
    series = body["indicators"]["series"]
    assert {"ma20", "rsi14", "macd", "macd_signal", "macd_histogram"} <= set(series)
    assert all(p["time"] <= scored["session"][:10] for p in series["ma20"])
    assert api.get("/api/stocks/TAA/prices", params={"run_id": run_id}).json()["indicators"] is None


# --- fake clock: the analysis day is today and its session has not closed yet ----------------

FAKE_DAY = date(2026, 10, 12)  # a Monday; the previous complete session is Fri 09/10


def _at_vn(day: date, hh: int, mm: int) -> datetime:
    from backend.app.core.clock import VN

    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN).astimezone(UTC)


@pytest.fixture
def intraday_api(tmp_path, monkeypatch):
    """Isolated DB: closed sessions up to 09/10 plus a 12/10 bar stored at 10:15 (session
    open). The clock is frozen at 10:30 on 12/10; tests move it with ``set_clock``."""
    from backend.app.core import clock
    from backend.app.data import store, universe
    from backend.app.reports import pdf

    engine = initialize_database(tmp_path / "intraday.sqlite3")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(pdf, "PROJECT_ROOT", tmp_path)
    now = {"t": _at_vn(FAKE_DAY, 10, 30)}
    monkeypatch.setattr(clock, "now_utc", lambda: now["t"])
    monkeypatch.setattr(main, "today", clock.today_vn)
    settings = _settings()
    monkeypatch.setattr(main, "load_settings", lambda: settings)

    closed = _sessions(260, FAKE_DAY - timedelta(days=3))
    for i, day in enumerate(closed):
        close = round(30 + 2 * math.sin(i / 9), 3)
        bar = dict(time=day.isoformat(), open=close, high=close + 0.5, low=close - 0.5)
        store.save_prices(
            "TAA", _batch([{**bar, "close": close, "volume": 10**6}], _at_vn(day, 16, 5), str(day))
        )
    # Intraday vintage of 12/10: known at 10:15, deliberately far from the last close so a
    # leak into the score or the chart cannot go unnoticed.
    live = dict(time=FAKE_DAY.isoformat(), open=45.0, high=46.0, low=44.0, close=45.5)
    store.save_prices("TAA", _batch([{**live, "volume": 10}], _at_vn(FAKE_DAY, 10, 15), "live"))
    roe = {"item": "ROE (%)", "item_en": "ROE (%)", "unit": "ratio", "statement": "ratio"}
    values = {"2025-Q2": 0.10, "2025-Q3": 0.11, "2025-Q4": 0.12, "2026-Q1": 0.13, "2026-Q2": 0.15}
    store.save_fundamentals(
        "TAA", _batch([{**roe, **values}], _at_vn(date(2026, 8, 14), 9, 0), "f")
    )
    store.save_news_check("TAA", _batch([], _at_vn(FAKE_DAY, 9, 0), "news"), "NO_NEWS")
    universe.store(engine, BASKET, FAKE_DAY, [], None, "SYNTHETIC")

    def set_clock(hh, mm):
        now["t"] = _at_vn(FAKE_DAY, hh, mm)

    client = TestClient(main.app, base_url=BASE)
    client.set_clock = set_clock
    client.engine = engine
    return client


def test_fake_clock_open_session_is_not_scored_nor_charted(intraday_api):
    api = intraday_api
    run_id = _run(api, symbols=["TAA"], as_of_date=FAKE_DAY.isoformat())
    stock = api.get("/api/stocks/TAA/analysis", params={"run_id": run_id}).json()
    assert stock["last_price"]["session"][:10] == "2026-10-09"
    assert stock["last_price"]["close"] != 45.5

    params = {"run_id": run_id, "indicators": "true"}
    chart = api.get("/api/stocks/TAA/prices", params=params).json()
    days = [str(b["time"])[:10] for b in chart["bars"]]
    assert max(days) == "2026-10-09" and "2026-10-12" not in days
    for points in chart["indicators"]["series"].values():
        assert all(p["time"] <= "2026-10-09" for p in points)
    # Without a run, "as of today" applies the same cutoff (session still open).
    by_day = api.get("/api/stocks/TAA/prices", params={"as_of": FAKE_DAY.isoformat()}).json()
    assert max(str(b["time"])[:10] for b in by_day["bars"]) == "2026-10-09"

    note = api.get("/api/rankings", params={"run_id": run_id}).json()["data_freshness"]
    assert "phiên 12/10/2026 chưa đóng cửa tại mốc cắt 10:30" in note["price_note"]


def test_fake_clock_after_the_close_the_closing_vintage_is_used(intraday_api):
    """Control case: the same day after 16:00, with the close stored, is scored and charted
    (so the test above fails for the right reason, not because 12/10 is never readable)."""
    from backend.app.data import store

    api = intraday_api
    api.set_clock(16, 30)
    close = dict(time=FAKE_DAY.isoformat(), open=30.0, high=31.0, low=29.5, close=30.4)
    store.save_prices("TAA", _batch([{**close, "volume": 10**6}], _at_vn(FAKE_DAY, 16, 10), "eod"))
    run_id = _run(api, symbols=["TAA"], as_of_date=FAKE_DAY.isoformat())
    stock = api.get("/api/stocks/TAA/analysis", params={"run_id": run_id}).json()
    assert stock["last_price"]["session"][:10] == "2026-10-12"
    assert stock["last_price"]["close"] == 30.4  # the closing vintage, not the 10:15 one
    chart = api.get("/api/stocks/TAA/prices", params={"run_id": run_id}).json()
    last = max(chart["bars"], key=lambda b: str(b["time"]))
    assert str(last["time"])[:10] == "2026-10-12" and last["close"] == 30.4
    note = api.get("/api/rankings", params={"run_id": run_id}).json()["data_freshness"]
    assert "đúng ngày phân tích" in note["price_note"]


def test_fake_clock_stock_pdf_chart_stops_at_the_scored_session_with_unit_and_source(
    intraday_api, monkeypatch
):
    """Regression (stage 6): the PDF chart used the run's cutoff, so the open 12/10 session
    stored at 10:15 was drawn, and bars carried no unit/source for the caption."""
    import io

    from pypdf import PdfReader

    from backend.app.reports import pdf

    seen = []
    original = pdf.create_report

    def capture(payload, kind="ranking", symbol=None):
        seen.append(payload)
        return original(payload, kind, symbol)

    monkeypatch.setattr(pdf, "create_report", capture)
    api = intraday_api
    run_id = _run(api, symbols=["TAA"], as_of_date=FAKE_DAY.isoformat())
    job = api.post("/api/reports/stock/TAA", json={"run_id": run_id}).json()
    result = api.get(f"/api/jobs/{job['job_id']}").json()
    assert result["status"] == "completed", result
    bars = next(s for s in seen[0]["stocks"] if s["symbol"] == "TAA")["prices"]
    assert max(str(b["time"])[:10] for b in bars) == "2026-10-09"
    assert all(b["price_unit"].startswith("nghìn VND") and b["source"] for b in bars)
    content = api.get(result["result"]["download_url"]).content
    text = " ".join(
        " ".join(p.extract_text() for p in PdfReader(io.BytesIO(content)).pages).split()
    )
    assert "Đơn vị: nghìn VND (giá điều chỉnh của nguồn)" in text
    assert "chưa đóng cửa tại mốc cắt 10:30" in text
