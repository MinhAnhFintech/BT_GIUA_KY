"""Stage 6: PDF content that must always be there, in correct Vietnamese.

Payloads are SYNTHETIC (tickers TAA/TAB/TAC, numbers made up for the test); the PDF is read
back with pypdf so the checks see what a reader would copy out of the file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pypdf import PdfReader

from backend.app.reports import pdf

DIACRITICS = "Thiếu dữ liệu tăng trưởng; ước lượng ổn định; sử dụng đồng bộ; chặn đỉnh ở mức ỹ ẵ ặ"
CONFIG_HASH = "a" * 64


def payload() -> dict:
    row = {
        "rank": 1,
        "rank_before_margin_cap": 3,
        "symbol": "TAA",
        "sector": "technology",
        "fa_score": 50.0,
        "ta_score": 61.25,
        "news_score": 50.0,
        "total_score": 54.0875,
        "total_score_before_margin_cap": 57.3125,
        "status": "COMPLETE",
        "reasons": [],
        "flags": ["MARGIN_PEAK_CAP", "VOLATILE_MARGIN"],
        "percentile": 100.0,
        "tier": "Nhóm 20% điểm cao nhất",
    }
    other = {**row, "rank": 2, "rank_before_margin_cap": 1, "symbol": "TAB", "flags": [],
             "fa_score": 70.0, "total_score": 51.0, "total_score_before_margin_cap": 51.0,
             "percentile": 0.0, "tier": "Nhóm 20% điểm thấp nhất"}  # fmt: skip
    prices = [
        {"time": f"2026-09-{d:02d}", "close": 20 + d / 10, "ma20": 20.5, "rsi14": 40 + d,
         "macd_histogram": (d - 10) / 100, "price_unit": "nghìn VND", "source": "SYNTHETIC"}
        for d in range(1, 29)
    ]  # fmt: skip
    return {
        "run_id": "11111111-2222-4333-8444-555555555555",
        "as_of_date": "2026-10-12",
        "known_at": "2026-10-12T07:08:29+00:00",
        "config_hash": CONFIG_HASH,
        "data_hash": "b" * 64,
        "result_hash": "c" * 64,
        "config_versions": {"scoring": "scoring-2.3.0", "sector_metrics": "sector-metrics-2.4.0"},
        "membership": {"basis": "OBSERVED_SNAPSHOT", "day": "2026-10-12", "source": "SYNTHETIC"},
        "data_freshness": {
            "price_note": "Ngày phân tích 12/10/2026; giá mới nhất: phiên 09/10/2026 "
            "(chưa có dữ liệu phiên 12/10/2026 tại mốc cắt)",
            "price_session_latest": "2026-10-09",
            "price_session_oldest": "2026-10-09",
            "financial_period_latest": "2026-06-30",
            "financial_period_oldest": "2026-06-30",
            "news_checked_latest": "2026-10-12T14:05:00+07:00",
            "news_checked_oldest": "2026-10-12T14:00:00+07:00",
            "stale_price_symbols": [],
        },
        "main_ranking": [row, other],
        "secondary_ranking": [
            {
                "symbol": "TAC",
                "sector": "technology",
                "status": "PARTIAL_ANALYSIS",
                "reasons": [DIACRITICS],
            }  # fmt: skip
        ],
        "stocks": [
            {
                **row,
                "fa_score_before_margin_cap": 58.0,
                "prices": prices,
                "breakdown": {"FA": {"score": 50, "weight": 0.45}},
            },  # fmt: skip
            {**other, "fa_score_before_margin_cap": 70.0},
            {"symbol": "TAC", "status": "PARTIAL_ANALYSIS", "reasons": [DIACRITICS]},
        ],
    }


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "PROJECT_ROOT", tmp_path)

    def build(kind="summary", symbol=None, data=None):
        path = pdf.create_report(data or payload(), kind, symbol)
        reader = PdfReader(path)
        pages = [page.extract_text() for page in reader.pages]
        return reader, pages, " ".join(" ".join(pages).split())

    return build


def test_vietnamese_text_round_trips_exactly_without_replacement_or_glyph_names(make):
    reader, _, text = make()
    assert DIACRITICS in text
    for word in ("Xếp hạng", "điểm tiêu chí", "Độ mới dữ liệu", "Tuyên bố miễn trừ trách nhiệm"):
        assert word.lower() in text.lower(), word
    assert "�" not in text and "/uni" not in text
    fonts = [
        font.get_object()
        for page in reader.pages
        for font in page["/Resources"]["/Font"].get_object().values()
    ]
    assert all(
        "/FontFile2" in f["/FontDescriptor"].get_object() for f in fonts if "/FontDescriptor" in f
    )


def test_summary_pdf_carries_every_mandatory_item(make):
    _, pages, text = make()
    assert pdf.DISCLAIMER in text
    assert text.count("không phải khuyến nghị đầu tư") >= 2  # top box and closing disclaimer
    assert CONFIG_HASH in text and "b" * 64 in text and "c" * 64 in text
    assert "scoring: scoring-2.3.0" in text and "sector_metrics: sector-metrics-2.4.0" in text
    assert "OBSERVED_SNAPSHOT ngày 2026-10-12" in text
    assert "chưa có dữ liệu phiên 12/10/2026 tại mốc cắt" in text  # data freshness
    assert "Kỳ BCTC 2026-06-30 2026-06-30" in text
    # Scores before and after the cap, side by side, and the "not validated" note.
    assert "S trước chặn" in text and "57,31" in text and "54,09" in text
    assert "CHƯA KIỂM CHỨNG bằng backtest" in text
    # Flags with their legend.
    assert "Chú giải cờ cảnh báo" in text
    assert "MARGIN_PEAK_CAP – Đã chặn điểm đỉnh biên" in text or "MARGIN_PEAK_CAP –" in text
    assert "VOLATILE_MARGIN – Biên lợi nhuận biến động" in text
    # Data-driven commentary only from payload numbers.
    assert "TAA: S 54,09 (trước chặn 57,31)" in text
    assert "Phương pháp và hạn chế" in text
    for number, page in enumerate(pages, 1):
        assert f"Trang {number}" in page
        assert "Scoring: scoring-2.3.0" in page and f"config {CONFIG_HASH[:12]}" in page


def test_no_buy_sell_wording_in_generated_text(make):
    for kind, symbol in (("summary", None), ("stock", "TAA")):
        _, _, text = make(kind, symbol)
        assert not re.search(r"\b(MUA|BÁN|Mua|Bán|mua vào|bán ra|khuyến nghị mua|nên mua)\b", text)


def test_summary_has_matplotlib_chart_and_stock_pdf_has_indicator_chart(make):
    def images(reader):
        count = 0
        for page in reader.pages:
            xobjects = page["/Resources"].get("/XObject")
            if xobjects:
                count += sum(
                    o.get_object().get("/Subtype") == "/Image"
                    for o in xobjects.get_object().values()
                )
        return count

    summary, _, text = make()
    assert images(summary) == 1 and "Hình: đóng góp FA/TA/NEWS" in text
    stock, _, text = make("stock", "TAA")
    assert images(stock) == 1 and "RSI14" in text
    assert "FA sau chặn: 50; trước chặn: 58" in text
    assert "Chi tiết: TAB" not in text  # per-stock PDF holds only the requested symbol


def test_missing_scores_are_dashes_not_zero(make):
    data = payload()
    data["main_ranking"][1]["news_score"] = None
    _, _, text = make(data=data)
    assert "TAB" in text
    row = text[text.index("2 1 TAB") :][:80]
    assert "—" in row and " 0 " not in row


def test_pdf_flag_legend_matches_the_dashboard():
    from backend.app.reports.flags import FLAGS

    ts = (Path(__file__).resolve().parents[2] / "frontend/src/lib/labels.ts").read_text("utf-8")
    block = ts[ts.index("export const FLAGS") :]
    block = block[: block.index("\n};")]
    labels = dict(re.findall(r"\n  ([A-Z_]+): \{\s*label: '([^']*)'", block))
    assert labels == {code: label for code, (label, _) in FLAGS.items()}


def test_pdf_sector_labels_match_the_dashboard():
    from backend.app.reports.flags import SECTORS

    ts = (Path(__file__).resolve().parents[2] / "frontend/src/lib/labels.ts").read_text("utf-8")
    block = ts[ts.index("export const SECTORS") :]
    block = block[: block.index("\n};")]
    assert dict(re.findall(r"\n  ([a-z_]+): '([^']*)'", block)) == SECTORS


def test_fa_raw_value_is_printed_with_its_unit_and_label(make):
    """Regression (stage 6): FA rows store "value" (TA rows "raw"); the PDF printed "—"."""
    data = payload()
    data["stocks"][0]["breakdown"] = {
        "FA": {
            "score": 50,
            "weight": 0.45,
            "detail": {
                "eps_yoy": {"value": 0.3277, "unit": "ratio", "period": "2026-Q2", "score": 97.37,
                            "weight": 0.3, "weighted_contribution": 29.21},
                "pe_relative_history": {"value": 0.7, "unit": "multiple", "period": "2026-Q2",
                                        "score": 100, "weight": 0.25},
            },
        },
        "TA": {"score": 61.25, "weight": 0.35,
               "detail": {"rsi14": {"raw": 23.6627, "score": 0, "weight": 0.2,
                                    "session": "2026-09-28"}}},
    }  # fmt: skip
    _, _, text = make("stock", "TAA", data)
    assert "Tăng trưởng EPS 32,8% 2026-Q2" in text
    assert "P/E so với lịch sử 3–5 năm 0,7x" in text
    assert "RSI 14 phiên 23,6627 2026-09-28" in text


def test_pdf_metric_and_event_labels_match_the_dashboard():
    from backend.app.reports.flags import EVENTS, METRICS

    ts = (Path(__file__).resolve().parents[2] / "frontend/src/lib/labels.ts").read_text("utf-8")
    for name, mirror in (("const METRICS", METRICS), ("export const EVENTS", EVENTS)):
        block = ts[ts.index(name) :]
        block = block[: block.index("\n};")]
        assert dict(re.findall(r"\n  ([a-z0-9_]+): '([^']*)'", block)) == mirror
