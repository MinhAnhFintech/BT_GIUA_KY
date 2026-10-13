"""Giai đoạn 6: định dạng số, biểu đồ SVG và dựng HTML báo cáo (bước HTML -> PDF chạy trong Docker)."""

import re
from datetime import date, timedelta

import pytest

from app.services import report_service as rs


def test_vietnamese_number_formats():
    assert rs.fmt_price(56.3) == "56.300"
    assert rs.fmt_number(1234.5, 1) == "1.234,5"
    assert rs.fmt_billion(70112.8) == "70,1 nghìn tỷ"
    assert rs.fmt_billion(810) == "810 tỷ"
    assert rs.fmt_pct(16.06, 1, signed=True) == "+16,1%"
    assert rs.fmt_pct(-33.58, 1, signed=True) == "-33,6%"
    assert rs.fmt_number(None) == rs.fmt_price(None) == rs.fmt_billion(None) == rs.fmt_pct(None) == "—"


def _bars(n: int = 60) -> list[dict]:
    start = date(2026, 1, 1)
    return [
        {"time": start + timedelta(days=i), "close": 50 + i * 0.1, "volume": 1_000_000 + i,
         "ma20": 50 + i * 0.08 if i >= 20 else None, "ma50": 50 + i * 0.05 if i >= 50 else None, "ma200": None}
        for i in range(n)
    ]


def test_each_svg_chart_has_unique_ids():
    # Nhiều biểu đồ trên cùng một trang PDF: id trùng làm clip-path của biểu đồ này cắt nhầm biểu đồ khác
    a, b = rs.price_chart(_bars()), rs.price_chart(_bars())
    ids_a = set(re.findall(r'id="([^"]+)"', a))
    ids_b = set(re.findall(r'id="([^"]+)"', b))
    assert ids_a and not ids_a & ids_b
    for ref in re.findall(r"url\(#([^)]+)\)", a):
        assert ref in ids_a  # tham chiếu nội bộ vẫn trỏ đúng id đã đổi tên
    assert 'width="100%"' in a[:300]
    assert rs.price_chart(_bars(5)) is None  # quá ít dữ liệu: bỏ biểu đồ


def test_valuation_chart_breaks_line_on_data_gap():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)] + [date(2025, 1, 1) + timedelta(days=i) for i in range(30)]
    valuation = {
        "primary_metric": "pe", "method": "P/E",
        "pe": {"median": 20.0, "p25": 15.0, "p75": 25.0},
        "history": [{"date": d, "pe": 20.0 + (i % 5)} for i, d in enumerate(days)],
    }
    svg = rs.valuation_chart(valuation)
    # Đường P/E bị ngắt (2 đoạn "M ... L ...") thay vì nối thẳng qua gần 1 năm không có dữ liệu
    path = max(re.findall(r'<path d="([^"]+)"[^>]*style="[^"]*stroke: #2a78d6', svg), key=len)
    assert path.count("M") >= 2


def test_report_request_validates_sections():
    from pydantic import ValidationError

    from app.schemas.report import ReportRequest

    assert ReportRequest(ticker="FPT").price_period == "1Y"
    with pytest.raises(ValidationError):
        ReportRequest(ticker="FPT", sections=["khong-co"])


def _db_available() -> bool:
    try:
        from sqlalchemy import text

        from app.core.database import SessionLocal

        with SessionLocal() as db:
            return db.execute(text("SELECT count(*) FROM stock_prices")).scalar() > 0
    except Exception:
        return False


@pytest.mark.skipif(not _db_available(), reason="cần PostgreSQL có dữ liệu (docker compose up -d db)")
def test_render_full_report_html_from_db():
    from app.core.database import SessionLocal
    from app.models import Stock
    from sqlalchemy import select

    with SessionLocal() as db:
        ticker = db.scalars(select(Stock.ticker).where(Stock.is_vn30.is_(True)).order_by(Stock.ticker)).first()
        ctx = rs.build_context(db, ticker, {"sections": ["summary", "technical", "fundamental"], "price_period": "6M"})
    html = rs.render_html(ctx)
    assert f"<h1>{ticker}</h1>" in html
    assert "Phân tích kỹ thuật" in html and "Phân tích cơ bản" in html
    assert "AI Insights" not in html  # mục không chọn thì không có
    assert html.count("<svg") >= 2
    assert "None" not in re.sub(r"<svg.*?</svg>", "", html, flags=re.S)  # không lộ giá trị rỗng ra trang in
