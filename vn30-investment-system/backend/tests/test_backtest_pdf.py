from pathlib import Path

from pypdf import PdfReader

from backend.app.backtest.synthetic import run_synthetic
from backend.app.core.config import load_settings
from backend.app.reports.pdf import create_report


def test_synthetic_backtest_pdf_has_unicode_scope_costs_and_versions():
    settings = load_settings().model_copy(deep=True)
    settings.backtest["random_baseline_runs"] = 1
    result = run_synthetic(settings)
    path = create_report(
        {
            "as_of_date": result["end_date"],
            "backtest_result": result,
            "stocks": [],
            "config_hash": result["config_hash"],
            "data_hash": result["data_hash"],
            "config_versions": {"backtest": "backtest-2.0.0"},
        },
        "backtest",
    )
    try:
        text = "\n".join(p.extract_text() for p in PdfReader(path).pages)
        for required in (
            "SYNTHETIC",
            "không phải bằng chứng hiệu quả",
            "walk-forward",
            "backtest-2.0.0",
            "Train/test",
            "0,15%",
            "0,10%",
            "NEWS",
            "không phải xác suất tăng giá",
            result["data_hash"],
            "FA_TA:on",
        ):
            assert required in text
        assert Path(path).stat().st_size > 10_000
    finally:
        path.unlink()
