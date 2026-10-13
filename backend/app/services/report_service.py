"""Xuất báo cáo phân tích cổ phiếu dạng PDF (Giai đoạn 6).

Luồng: gom dữ liệu (giá, PTKT, PTCB, định giá, AI insights, BCTC đã bóc tách) -> vẽ biểu đồ SVG bằng matplotlib
(WeasyPrint không chạy JavaScript nên không dùng được biểu đồ web) -> đổ vào Jinja2 `templates/report_template.html`
-> WeasyPrint render PDF khổ A4 -> lưu `static/reports/`.

Màu biểu đồ dùng đúng bảng màu đã kiểm định của giao diện web (chế độ sáng - bản in).
WeasyPrint cần thư viện Pango (có sẵn trong image Docker); trên Windows cần cài GTK runtime.
"""

import io
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, Undefined, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CompanyDocument, ExtractionStatus, ReportTask, TaskStatus
from app.repositories import FinancialRepository
from app.services.analysis_service import StockAnalysisService
from app.services.document_client import Category

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = APP_DIR.parent
TEMPLATE_DIR = APP_DIR / "templates"
REPORT_DIR = BACKEND_DIR / "static" / "reports"
TZ = ZoneInfo(settings.TIMEZONE)

SECTIONS = {
    "summary": "Tóm tắt & khuyến nghị",
    "technical": "Phân tích kỹ thuật",
    "fundamental": "Phân tích cơ bản & định giá",
    "ai": "AI Insights (tin tức, báo cáo thường niên)",
    "documents": "Kiểm chứng BCTC (PDF gốc)",
}
PRICE_PERIODS = {"6M": 126, "1Y": 252, "2Y": 504}

# Bảng màu giao diện web (đã kiểm định CVD), chế độ sáng
INK, MUTED, GRID = "#1f1f1f", "#8a8a8a", "#e6e6e6"
SERIES = ("#2a78d6", "#eb6834", "#1baf7a")
UP, DOWN, NEUTRAL = "#0ca30c", "#d03b3b", "#8a8a8a"


# ====================================================================== Định dạng số (kiểu Việt Nam)


def _vi(value: float, digits: int) -> str:
    text = f"{value:,.{digits}f}"
    return text.replace(",", "§").replace(".", ",").replace("§", ".")


def _missing(value: Any) -> bool:
    return value is None or isinstance(value, Undefined)


def fmt_number(value: Any, digits: int = 2) -> str:
    return "—" if _missing(value) else _vi(float(value), digits)


def fmt_price(thousand: Any) -> str:
    """Giá (nghìn đồng) -> '57.100'."""
    return "—" if _missing(thousand) else _vi(round(float(thousand) * 1000), 0)


def fmt_billion(value: Any) -> str:
    """Tỷ đồng -> '1.234 tỷ' / '12,3 nghìn tỷ'."""
    if _missing(value):
        return "—"
    v = float(value)
    return f"{_vi(v / 1000, 1)} nghìn tỷ" if abs(v) >= 1000 else f"{_vi(v, 0)} tỷ"


def fmt_pct(value: Any, digits: int = 1, signed: bool = False) -> str:
    if _missing(value):
        return "—"
    v = float(value)
    return f"{'+' if signed and v > 0 else ''}{_vi(v, digits)}%"


# ====================================================================== Biểu đồ SVG


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "svg.fonttype": "none",  # giữ chữ là chữ: WeasyPrint vẽ bằng font của trang (có dấu tiếng Việt)
        "font.family": "sans-serif",
        "font.sans-serif": ["Noto Sans", "DejaVu Sans", "Arial"],
        "font.size": 8,
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
    })
    return plt


def _svg(fig) -> str:
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight", transparent=True)
    _plt().close(fig)
    svg = buf.getvalue()
    svg = svg[svg.index("<svg"):]
    # Nhiều biểu đồ trên cùng trang: matplotlib đánh id giống nhau (patch_1, clip path...) -> thêm tiền tố riêng
    prefix = f"c{uuid.uuid4().hex[:6]}_"
    svg = re.sub(r'id="([^"]+)"', lambda m: f'id="{prefix}{m[1]}"', svg)
    svg = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{prefix}{m[1]})", svg)
    svg = re.sub(r'href="#([^"]+)"', lambda m: f'href="#{prefix}{m[1]}"', svg)
    # Bỏ kích thước cố định để SVG co giãn theo khung trong trang in
    return re.sub(r'(<svg[^>]*?) width="[^"]+" height="[^"]+"', r'\1 width="100%"', svg, count=1)


def price_chart(bars: list[dict[str, Any]]) -> str | None:
    if len(bars) < 20:
        return None
    plt = _plt()
    import matplotlib.dates as mdates

    dates = [b["time"] for b in bars]
    fig, (ax, axv) = plt.subplots(2, 1, figsize=(7.2, 3.3), sharex=True, gridspec_kw={"height_ratios": [3.2, 1]})
    ax.plot(dates, [b["close"] for b in bars], color=INK, linewidth=1.2, label="Giá đóng cửa")
    for key, color, label in (("ma20", SERIES[0], "MA20"), ("ma50", SERIES[1], "MA50"), ("ma200", SERIES[2], "MA200")):
        points = [(b["time"], b[key]) for b in bars if b.get(key) is not None]
        if points:
            ax.plot([p[0] for p in points], [p[1] for p in points], color=color, linewidth=1.0, label=label)
    ax.set_ylabel("nghìn đồng")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=4, frameon=False, fontsize=7, borderaxespad=0.2)
    colors = [UP if i == 0 or b["close"] >= bars[i - 1]["close"] else DOWN for i, b in enumerate(bars)]
    axv.bar(dates, [b["volume"] / 1e6 for b in bars], color=colors, width=1.0, alpha=0.5)
    axv.set_ylabel("KL (tr)")
    axv.grid(axis="x", visible=False)
    axv.xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    fig.align_ylabels()
    return _svg(fig)


def valuation_chart(valuation: dict[str, Any] | None) -> str | None:
    if not valuation:
        return None
    key = valuation["primary_metric"]
    stats = valuation[key]
    points = [(p["date"], p[key]) for p in valuation["history"] if p.get(key) is not None]
    if len(points) < 10 or stats.get("median") is None:
        return None
    plt = _plt()
    import matplotlib.dates as mdates

    fig, ax = plt.subplots(figsize=(7.2, 2.2))
    if stats.get("p25") is not None and stats.get("p75") is not None:
        ax.axhspan(stats["p25"], stats["p75"], color=SERIES[0], alpha=0.1, linewidth=0, label="Vùng P25–P75")
    ax.axhline(stats["median"], color=MUTED, linewidth=0.8, label=f"Trung vị {fmt_number(stats['median'], 1)}x")
    # Ngắt nét ở khoảng thiếu dữ liệu (> 20 ngày) thay vì nối thẳng gây hiểu nhầm
    xs, ys = [], []
    for i, (day, value) in enumerate(points):
        if i and (day - points[i - 1][0]).days > 20:
            xs.append(day)
            ys.append(float("nan"))
        xs.append(day)
        ys.append(value)
    ax.plot(xs, ys, color=SERIES[0], linewidth=1.2, label=valuation["method"])
    ax.set_ylabel("lần")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=3, frameon=False, fontsize=7, borderaxespad=0.2)
    return _svg(fig)


def results_chart(periods: list[dict[str, Any]]) -> str | None:
    rows = [p for p in periods if p.get("revenue") is not None or p.get("net_income") is not None][-6:]
    if len(rows) < 2:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.2, 2.2))
    xs = range(len(rows))
    width = 0.38
    ax.bar([x - width / 2 for x in xs], [(p["revenue"] or 0) / 1000 for p in rows], width, color=SERIES[0], label="Doanh thu")
    ax.bar([x + width / 2 for x in xs], [(p["net_income"] or 0) / 1000 for p in rows], width, color=SERIES[1], label="LNST cổ đông mẹ")
    ax.set_xticks(list(xs), [p["label"] for p in rows])
    ax.set_ylabel("nghìn tỷ đồng")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=2, frameon=False, fontsize=7, borderaxespad=0.2)
    return _svg(fig)


def sentiment_chart(weekly: list[dict[str, Any]]) -> str | None:
    if len(weekly) < 2:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.2, 1.7))
    labels = [f"{w['week_start'][8:10]}/{w['week_start'][5:7]}" for w in weekly]
    xs = list(range(len(weekly)))
    pos = [w["positive"] for w in weekly]
    neu = [w["neutral"] for w in weekly]
    neg = [w["negative"] for w in weekly]
    ax.bar(xs, pos, color=UP, label="Tích cực", edgecolor="white", linewidth=0.6)
    ax.bar(xs, neu, bottom=pos, color=NEUTRAL, label="Trung lập", edgecolor="white", linewidth=0.6)
    ax.bar(xs, neg, bottom=[p + n for p, n in zip(pos, neu)], color=DOWN, label="Tiêu cực", edgecolor="white", linewidth=0.6)
    ax.set_xticks(xs, labels)
    ax.set_ylabel("số tin")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=3, frameon=False, fontsize=7, borderaxespad=0.2)
    return _svg(fig)


# ====================================================================== Gom dữ liệu


def _period_label(p: Any) -> str:
    return f"Q{p.quarter}/{str(p.year)[2:]}" if p.quarter else str(p.year)


def _financial_rows(periods: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "label": _period_label(p), "revenue": p.revenue, "net_income": p.net_income, "gross_margin": p.gross_margin,
            "net_margin": p.net_margin, "roe": p.roe, "roa": p.roa, "eps": p.eps, "pe": p.pe, "pb": p.pb,
            "debt_to_equity": p.debt_to_equity,
        }
        for p in periods
    ]


def build_context(db: Session, ticker: str, options: dict[str, Any]) -> dict[str, Any]:
    analysis = StockAnalysisService(db)
    stock = analysis.get_stock(ticker)
    dashboard = analysis.dashboard(ticker)
    sections = [s for s in options.get("sections") or list(SECTIONS) if s in SECTIONS]
    period = options.get("price_period") if options.get("price_period") in PRICE_PERIODS else "1Y"

    ctx: dict[str, Any] = {
        "ticker": stock.ticker,
        "d": dashboard,
        "sections": sections,
        "section_names": SECTIONS,
        "price_period": period,
        "generated_at": datetime.now(TZ),
        "charts": {},
    }
    if "technical" in sections:
        bars = analysis.chart(ticker, PRICE_PERIODS[period], True)["bars"]
        ctx["charts"]["price"] = price_chart(bars)
    if "fundamental" in sections:
        repo = FinancialRepository(db)
        annual = _financial_rows(list(repo.get_periods(stock.id, quarterly=False))[-5:])
        quarterly = _financial_rows(list(repo.get_periods(stock.id, quarterly=True))[-4:])
        ctx.update(annual=annual, quarterly=quarterly)
        ctx["charts"]["results"] = results_chart(annual)
        ctx["charts"]["valuation"] = valuation_chart(dashboard["fundamental"].get("valuation"))
    if "ai" in sections:
        from app.services.insight_service import InsightService

        insights = InsightService(db).insights(ticker)
        ctx["insights"] = insights
        ctx["charts"]["sentiment"] = sentiment_chart(insights["sentiment"]["weekly"])
    if "documents" in sections:
        docs = db.scalars(
            select(CompanyDocument).where(
                CompanyDocument.stock_id == stock.id,
                CompanyDocument.category == Category.FINANCIAL_STATEMENT,
                CompanyDocument.status == ExtractionStatus.COMPLETED,
            ).order_by(CompanyDocument.year.desc(), CompanyDocument.quarter.desc())
        ).all()
        ctx["statements"] = [{"doc": d, **(d.extracted_data or {})} for d in docs[:2]]
    return ctx


# ====================================================================== Render


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html"]))
    env.filters.update(num=fmt_number, price=fmt_price, billion=fmt_billion, pct=fmt_pct)
    return env


def render_html(context: dict[str, Any]) -> str:
    return _env().get_template("report_template.html").render(**context)


def write_pdf(html: str, target: Path) -> Path:
    try:
        from weasyprint import HTML
    except OSError as exc:  # thiếu Pango/GTK (Windows chưa cài GTK runtime)
        raise RuntimeError(
            "WeasyPrint thiếu thư viện hệ thống Pango. Chạy backend bằng Docker (đã cài sẵn) hoặc cài GTK runtime "
            "theo hướng dẫn https://doc.courtbouillon.org/weasyprint/stable/first_steps.html"
        ) from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html, base_url=str(TEMPLATE_DIR)).write_pdf(str(target))
    return target


def report_filename(ticker: str, task_id: uuid.UUID) -> str:
    return f"{ticker}_{datetime.now(TZ):%Y%m%d_%H%M}_{str(task_id)[:8]}.pdf"


def generate_report(task_id: uuid.UUID) -> None:
    """Chạy trong BackgroundTasks: PENDING -> PROCESSING -> COMPLETED / FAILED."""
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        task = db.get(ReportTask, task_id)
        if task is None:
            return
        task.status = TaskStatus.PROCESSING
        db.commit()
        try:
            context = build_context(db, task.ticker, task.options or {})
            html = render_html(context)
            target = write_pdf(html, REPORT_DIR / report_filename(task.ticker, task.id))
            task.file_path = f"reports/{target.name}"
            task.status = TaskStatus.COMPLETED
            task.completed_at = datetime.now(TZ)
            logger.info("Báo cáo %s: %s (%.0f KB)", task.ticker, target.name, target.stat().st_size / 1024)
        except Exception as exc:
            db.rollback()
            task = db.get(ReportTask, task_id)
            task.status = TaskStatus.FAILED
            task.error_message = str(exc)[:2000]
            logger.exception("Xuất báo cáo %s thất bại", task.ticker)
        db.commit()
