"""Generate auditable Vietnamese PDF reports from an immutable analysis payload.

Three kinds: ``ranking``/``summary`` (all stocks), ``stock`` (one symbol, on request) and
``backtest`` (a stored backtest result). Every PDF carries the disclaimer, the configuration
versions and hash, the data cutoff and freshness, warning flags with their legend and the
scores before and after the margin cap. Text is set in an embedded Unicode TrueType font
(DejaVu Sans shipped with matplotlib), so Vietnamese diacritics survive extraction.
Vector price/contribution charts are drawn with ReportLab; indicator, contribution and
backtest charts with matplotlib (PNG). Nothing is computed here that is not in the payload.
"""

from __future__ import annotations

import io
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from backend.app.core.config import PROJECT_ROOT
from backend.app.reports.flags import EVENTS, flag_text, metric_label, sector_label

DISCLAIMER = (
    "Công cụ hỗ trợ phân tích, không phải khuyến nghị đầu tư. Điểm không đại diện "
    "cho xác suất tăng giá hoặc tỷ suất lợi nhuận dự kiến."
)
KIND_TITLE = {
    "ranking": "BÁO CÁO TỔNG HỢP XẾP HẠNG THEO ĐIỂM TIÊU CHÍ – VN30",
    "summary": "BÁO CÁO TỔNG HỢP XẾP HẠNG THEO ĐIỂM TIÊU CHÍ – VN30",
    "stock": "BÁO CÁO PHÂN TÍCH CỔ PHIẾU",
    "backtest": "BÁO CÁO BACKTEST (KIỂM ĐỊNH LỊCH SỬ)",
}
COMPONENT_COLORS = {"FA": "#1465ad", "TA": "#c27d13", "NEWS": "#31866b"}
# Statement lines shown first in the stock PDF (matched in order, case-insensitive).
KEY_LINES = (
    "doanh thu thuần",
    "lợi nhuận gộp",
    "lợi nhuận sau thuế của cổ đông",
    "lợi nhuận sau thuế",
    "lãi/(lỗ) thuần sau thuế",
    "tổng cộng tài sản",
    "vốn chủ sở hữu",
    "lưu chuyển tiền thuần từ hoạt động kinh doanh",
    "lưu chuyển tiền tệ ròng từ các hoạt động sản xuất kinh doanh",
    "thu nhập lãi thuần",
    "tổng thu nhập hoạt động",
)


def font_path() -> Path:
    """Unicode TTF with Vietnamese glyphs; matplotlib's DejaVu Sans first (always present)."""
    candidates = []
    try:
        import matplotlib

        candidates.append(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf")
    except ImportError:
        pass
    candidates += [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    font = next((p for p in candidates if p.exists()), None)
    if font is None:
        raise RuntimeError("Cần font DejaVuSans hoặc Arial để xuất PDF tiếng Việt.")
    return font


def _versions(payload: dict) -> dict:
    versions = dict(payload.get("config_versions") or {})
    if payload.get("scoring_version"):
        versions.setdefault("scoring", payload["scoring_version"])
    return versions


def _png(figure, dpi: int = 110):
    from reportlab.platypus import Image

    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=dpi, bbox_inches="tight")
    width, height = figure.get_size_inches()
    import matplotlib.pyplot as plt

    plt.close(figure)
    buffer.seek(0)
    from reportlab.lib.units import inch

    scale = min(1.0, 7.0 / width)
    return Image(buffer, width=width * inch * scale, height=height * inch * scale)


def _pyplot():
    """matplotlib without a display; DejaVu Sans has the Vietnamese glyphs."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8})
    return plt


def _figure(width: float, height: float):
    return _pyplot().subplots(figsize=(width, height))


def contribution_figure(rows: list[dict]):
    """Stacked horizontal bars: weight × score of FA/TA/NEWS per stock (main ranking)."""
    rows = [
        r
        for r in rows
        if all(isinstance(r.get(f"{c}_score"), int | float) for c in ("fa", "ta", "news"))
    ]
    if not rows:
        return None
    weights = {"FA": 0.45, "TA": 0.35, "NEWS": 0.20}
    figure, axis = _figure(7.0, max(2.0, 0.22 * len(rows) + 0.8))
    labels = [r["symbol"] for r in rows][::-1]
    left = [0.0] * len(rows)
    for component, weight in weights.items():
        values = [r[f"{component.lower()}_score"] * weight for r in rows][::-1]
        axis.barh(labels, values, left=left, color=COMPONENT_COLORS[component], label=component)
        left = [a + b for a, b in zip(left, values, strict=True)]
    axis.set_xlim(0, 100)
    axis.set_xlabel("Đóng góp vào S (điểm, thang 0–100)")
    axis.legend(ncols=3, loc="lower right", frameon=False)
    axis.spines[["top", "right"]].set_visible(False)
    return figure


def indicator_figure(prices: list[dict]):
    """RSI14 and MACD histogram of the charted window, gaps left empty (no fill)."""
    rows = [r for r in prices if isinstance(r.get("rsi14"), int | float)]
    if len(rows) < 2:
        return None
    figure, (rsi, macd) = _pyplot().subplots(2, 1, figsize=(7.0, 2.8), sharex=True)
    x = list(range(len(prices)))

    def series(key):
        return [
            r.get(key) if isinstance(r.get(key), int | float) and math.isfinite(r[key]) else None
            for r in prices
        ]

    rsi.plot(x, [v if v is not None else float("nan") for v in series("rsi14")], color="#7c4da5")
    rsi.axhline(30, color="#999", lw=0.6, ls="--")
    rsi.axhline(60, color="#999", lw=0.6, ls="--")
    rsi.set_ylabel("RSI14")
    hist = series("macd_histogram")
    macd.bar(
        x, [v or 0 for v in hist], color=["#31866b" if (v or 0) >= 0 else "#b4232b" for v in hist]
    )
    macd.set_ylabel("MACD hist.")
    ticks = [0, len(prices) - 1]
    macd.set_xticks(ticks, [str(prices[i].get("time", ""))[:10] for i in ticks])
    for axis in (rsi, macd):
        axis.spines[["top", "right"]].set_visible(False)
    return figure


def create_report(payload: dict, kind: str = "ranking", symbol: str | None = None) -> Path:
    from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    pdfmetrics.registerFont(TTFont("Vietnamese", str(font_path())))
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = "Vietnamese"
    styles["Normal"].fontSize = 9
    styles["Normal"].leading = 12
    folder = PROJECT_ROOT / "reports_out"
    folder.mkdir(exist_ok=True)
    path = folder / f"{kind}-{uuid4().hex}.pdf"
    story = []
    created_at = datetime.now(UTC)
    versions = _versions(payload)
    scoring_version = versions.get("scoring") or "Chưa có"
    flags_seen: set[str] = set()

    def para(value, style="Normal"):
        story.append(Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style]))
        story.append(Spacer(1, 0.15 * cm))

    def boxed(value):
        cell = Paragraph(escape(str(value)), styles["Normal"])
        box = Table([[cell]], colWidths=[18 * cm], hAlign="LEFT")
        box.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#b45309")),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7ed")),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.extend([box, Spacer(1, 0.25 * cm)])

    small = ParagraphStyle("Small", parent=styles["Normal"], fontSize=7.5, leading=9.5)

    def number(value, digits=2):
        """Vietnamese number style (1.234,56); missing is a dash, never 0."""
        if value is None:
            return "—"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(value):
                return "—"
            text = f"{value:,.{digits}f}"
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return text.replace(",", "_").replace(".", ",").replace("_", ".")
        return str(value)

    def raw_value(value, unit):
        """Indicator value with its unit: ratios as %, multiples as x; missing is a dash."""
        if not isinstance(value, int | float) or isinstance(value, bool):
            return "—"
        if unit == "ratio":
            return f"{number(value * 100, 1)}%"
        if unit == "multiple":
            return f"{number(value, 2)}x"
        return f"{number(value, 4)} {unit or ''}".strip()

    def table(rows, widths, compact=False):
        style = small if compact else styles["Normal"]
        cells = [[Paragraph(escape(str(cell)), style) for cell in row] for row in rows]
        result = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
        pad = 3 if compact else 5
        result.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        story.extend([result, Spacer(1, 0.25 * cm)])

    def image(figure, caption):
        if figure is None:
            return
        story.append(_png(figure))
        para(caption)

    def source_caption(records, unit_key="unit"):
        records = [row for row in records if isinstance(row, dict)]
        units = sorted({str(row[unit_key]) for row in records if row.get(unit_key)})
        sources = sorted(
            {
                str(row.get("source_url") or row.get("source"))
                for row in records
                if row.get("source_url") or row.get("source")
            }
        )
        fetched = sorted({str(row["fetched_at"]) for row in records if row.get("fetched_at")})
        fetched_label = (
            " → ".join([fetched[0], fetched[-1]])
            if len(fetched) > 1
            else (fetched[0] if fetched else "Chưa ghi nhận")
        )
        para(
            f"Đơn vị: {', '.join(units) or 'Chưa xác minh'}; "
            f"nguồn: {'; '.join(sources) or 'Chưa có nguồn'}; "
            f"lấy lúc: {fetched_label}"
        )

    def price_chart(records):
        records = records[-120:]
        if len(records) < 2:
            return
        keys = ["close"] + [
            key
            for key in ("ma20", "ma50", "ma200")
            if any(row.get(key) is not None for row in records)
        ]
        values = [
            float(row[key])
            for row in records
            for key in keys
            if isinstance(row.get(key), (int, float)) and math.isfinite(row[key])
        ]
        if not values:
            return
        low, high = min(values), max(values)
        spread = high - low or max(high * 0.02, 1)
        drawing = Drawing(460, 165)
        drawing.add(Line(55, 28, 450, 28, strokeColor=colors.lightgrey))
        palette = [colors.HexColor(c) for c in ("#1465ad", "#c27d13", "#7c4da5", "#31866b")]
        for k, key in enumerate(keys):
            points = []
            for i, row in enumerate(records):
                value = row.get(key)
                if isinstance(value, (int, float)) and math.isfinite(value):
                    points.extend(
                        [55 + i * 395 / (len(records) - 1), 28 + (value - low) * 100 / spread]
                    )
                else:
                    if len(points) >= 4:
                        drawing.add(PolyLine(points, strokeColor=palette[k], strokeWidth=1.3))
                    points = []
            if len(points) >= 4:
                drawing.add(PolyLine(points, strokeColor=palette[k], strokeWidth=1.3))
            drawing.add(
                String(
                    65 + k * 95,
                    145,
                    "Giá đóng cửa" if key == "close" else key.upper(),
                    fontName="Vietnamese",
                    fontSize=8,
                    fillColor=palette[k],
                )
            )
        for y, value in [(28, low), (128, high)]:
            drawing.add(String(2, y, number(value), fontName="Vietnamese", fontSize=7))
        for x, row in [(55, records[0]), (360, records[-1])]:
            drawing.add(
                String(
                    x,
                    9,
                    str(row.get("time", row.get("date", "")))[:10],
                    fontName="Vietnamese",
                    fontSize=8,
                )
            )
        story.extend([drawing, Spacer(1, 0.2 * cm)])
        source_caption(records, "price_unit")

    def contribution_chart(detail):
        drawing = Drawing(460, 90)
        breakdown = detail.get("breakdown", detail.get("composite", {}))
        plotted = False
        for i, key in enumerate(("FA", "TA", "NEWS")):
            component = breakdown.get(key, {})
            score = component.get("score", detail.get(f"{key.lower()}_score"))
            weight = component.get("weight")
            # A missing weight cannot be replaced by an assumed contribution.
            contribution = (
                score * weight
                if isinstance(score, (int, float)) and isinstance(weight, (int, float))
                else None
            )
            y = 68 - i * 25
            drawing.add(String(0, y + 2, key, fontName="Vietnamese", fontSize=9))
            if contribution is None:
                drawing.add(
                    String(65, y + 2, "Chưa đủ điểm/trọng số", fontName="Vietnamese", fontSize=8)
                )
            else:
                plotted = True
                drawing.add(
                    Rect(
                        65,
                        y,
                        max(contribution, 0) * 5,
                        12,
                        fillColor=colors.HexColor("#1465ad"),
                        strokeColor=None,
                    )
                )
                drawing.add(
                    String(
                        325, y + 2, f"{contribution:.2f} điểm", fontName="Vietnamese", fontSize=8
                    )
                )
        if plotted:
            story.append(drawing)

    def flag_lines(flags):
        if not flags:
            return
        for flag in flags:
            flags_seen.add(flag.split(":", 1)[0])
        labels = [f"{flag_text(f)[0]} ({f})" for f in flags]
        para("Cờ cảnh báo: " + "; ".join(labels))

    def metadata():
        membership = payload.get("membership") or {}
        rows = [
            ["Mục", "Giá trị"],
            ["Ngày phân tích", payload.get("as_of_date", "Chưa xác định")],
            ["Mốc cắt dữ liệu (known_at)", payload.get("known_at", "Chưa có")],
            ["Lần chạy (run_id)", payload.get("run_id", payload.get("id", "Chưa có"))],
            [
                "Phiên bản cấu hình",
                "; ".join(f"{k}: {v}" for k, v in sorted(versions.items())) or "Chưa có",
            ],
            ["config_hash", payload.get("config_hash", "Chưa có")],
            ["data_hash", payload.get("data_hash", "Chưa có")],
            ["result_hash", payload.get("result_hash", "Chưa có")],
            [
                "Căn cứ rổ VN30",
                f"{membership.get('basis', 'Chưa có')} ngày {membership.get('day', '—')} "
                f"({membership.get('source', '—')})"
                if membership
                else "Chưa có",
            ],
        ]
        table(rows, [4.2 * cm, 13.8 * cm], compact=True)

    def freshness_block():
        fresh = payload.get("data_freshness")
        para("Độ mới dữ liệu", "Heading2")
        if not fresh:
            sessions = sorted(
                str((s.get("last_price") or {}).get("session"))
                for s in payload.get("stocks", [])
                if isinstance(s, dict) and (s.get("last_price") or {}).get("session")
            )
            para(
                f"Phiên giá mới nhất / cũ nhất: {sessions[-1] if sessions else '—'} / "
                f"{sessions[0] if sessions else '—'}"
            )
            return
        para(fresh.get("price_note", ""))
        table(
            [
                ["Chỉ tiêu", "Mới nhất", "Cũ nhất"],
                [
                    "Phiên giá",
                    fresh.get("price_session_latest") or "—",
                    fresh.get("price_session_oldest") or "—",
                ],
                [
                    "Kỳ BCTC",
                    fresh.get("financial_period_latest") or "—",
                    fresh.get("financial_period_oldest") or "—",
                ],
                [
                    "Kiểm tra tin",
                    fresh.get("news_checked_latest") or "—",
                    fresh.get("news_checked_oldest") or "—",
                ],
            ],
            [5 * cm, 6.5 * cm, 6.5 * cm],
        )
        stale = fresh.get("stale_price_symbols") or []
        para(f"Mã có giá cũ hơn ngưỡng: {', '.join(stale) if stale else 'không có'}")

    def commentary(row: dict) -> str:
        """Data-driven one-liner: only numbers and labels present in the payload."""
        parts = [
            f"{row.get('symbol')}: S {number(row.get('total_score'))}"
            f" (trước chặn {number(row.get('total_score_before_margin_cap'))})"
        ]
        if row.get("percentile") is not None:
            parts.append(f"phân vị {number(row.get('percentile'))} – {row.get('tier', '')}")
        scores = {c: row.get(f"{c.lower()}_score") for c in ("FA", "TA", "NEWS")}
        known = {k: v for k, v in scores.items() if isinstance(v, int | float)}
        if known:
            high = max(known, key=known.get)
            low = min(known, key=known.get)
            parts.append(
                f"thành phần cao nhất {high} {number(known[high])}, "
                f"thấp nhất {low} {number(known[low])}"
            )
        if row.get("flags"):
            parts.append("cờ: " + ", ".join(flag_text(f)[0] for f in row["flags"]))
        return "; ".join(parts) + "."

    title = KIND_TITLE.get(kind, KIND_TITLE["ranking"])
    para(f"{title} {symbol}" if symbol else title, "Title")
    para(f"Loại: {kind}; mã: {symbol or 'Toàn bộ'}")
    para(f"Xuất lúc: {created_at.isoformat()}")
    para(f"Ngày phân tích: {payload.get('as_of_date', 'Chưa xác định')}")
    para(
        f"Run: {payload.get('run_id', payload.get('id', 'Chưa có'))}; "
        f"config_hash: {payload.get('config_hash', 'Chưa có')}"
    )
    boxed(DISCLAIMER)
    metadata()
    freshness_block()
    para("S = 45% FA + 35% TA + 20% NEWS. Thiếu thành phần: không xếp hạng tổng.")
    para(
        "Cột 'S' đã áp quy tắc chặn đỉnh biên lợi nhuận (cờ MARGIN_PEAK_CAP); cột 'S trước "
        "chặn' và 'Hạng trước' là kết quả khi không chặn. Quy tắc này CHƯA KIỂM CHỨNG bằng "
        "backtest (giai đoạn 7). Điểm là mức đáp ứng tiêu chí, không phải xác suất tăng giá."
    )
    entries = payload.get("main_ranking", payload.get("ranking", [])) or []
    secondary = payload.get("secondary_ranking", payload.get("secondary", [])) or []
    for heading, rows in [("Bảng xếp hạng chính", entries), ("Bảng dữ liệu chưa đủ", secondary)]:
        rows = [r for r in rows if not symbol or r.get("symbol") == symbol]
        if symbol and not rows:
            continue
        para(heading, "Heading2")
        if not rows:
            para("Chưa có kết quả phù hợp.")
            continue
        data = [
            [
                "Hạng",
                "Hạng trước chặn",
                "Mã",
                "Ngành",
                "FA",
                "TA",
                "NEWS",
                "S",
                "S trước chặn",
                "Trạng thái",
                "Giải thích",
            ]
        ]
        for row in rows:
            if symbol and row.get("symbol") != symbol:
                continue
            for flag in row.get("flags") or []:
                flags_seen.add(flag.split(":", 1)[0])
            data.append(
                [
                    row.get("rank") or "—",
                    row.get("rank_before_margin_cap") or "—",
                    row.get("symbol", "—"),
                    sector_label(row.get("sector")),
                    number(row.get("fa_score")),
                    number(row.get("ta_score")),
                    number(row.get("news_score")),
                    number(row.get("total_score")),
                    number(row.get("total_score_before_margin_cap")),
                    row.get("status", "—"),
                    "; ".join(row.get("reasons", [])) or "—",
                ]
            )
        table(data, [v * cm for v in (1, 1.2, 1.1, 2, 1.1, 1.1, 1.2, 1.2, 1.4, 2.4, 4.3)], True)
    shown = [r for r in entries if not symbol or r.get("symbol") == symbol]
    if not symbol and shown:
        image(
            contribution_figure(shown),
            "Hình: đóng góp FA/TA/NEWS vào S (trọng số × điểm) của các mã ở bảng chính. Nguồn: "
            "điểm của lần chạy trên; dữ liệu đầu vào vnstock/VCI tại mốc cắt.",
        )
        para("Nhận định ngắn từng mã (sinh từ số liệu của lần chạy)", "Heading2")
        for row in shown:
            para("• " + commentary(row))
    details = payload.get(
        "stocks", payload.get("stock_details", payload.get("results", payload.get("details", {})))
    )
    if isinstance(details, list):
        details = {str(item.get("symbol", i)): item for i, item in enumerate(details)}
    if isinstance(details, dict) and (symbol or kind == "stock" or not entries):
        for key, value in details.items():
            if symbol and key != symbol:
                continue
            para(f"Chi tiết: {key}", "Heading2")
            para(
                f"Ngành: {sector_label(value.get('sector'))}; "
                f"trạng thái: {value.get('status', 'Chưa có')}"
            )
            if "total_score" in value or "total_score_before_margin_cap" in value:
                para(
                    f"S sau chặn đỉnh biên: {number(value.get('total_score'))}; trước chặn: "
                    f"{number(value.get('total_score_before_margin_cap'))}. FA sau chặn: "
                    f"{number(value.get('fa_score'))}; trước chặn: "
                    f"{number(value.get('fa_score_before_margin_cap'))} "
                    "(quy tắc chưa kiểm chứng bằng backtest)"
                )
            flag_lines(value.get("flags"))
            for reason in value.get("reasons", []):
                para(f"• {reason}")
            price_chart(value.get("prices", []))
            image(
                indicator_figure(value.get("prices", [])[-120:]),
                "Hình: RSI14 (đường 30/60 là ngưỡng chấm điểm) và histogram MACD 12/26/9, tính "
                "bởi hệ thống từ giá điều chỉnh của nguồn (vnstock/VCI) trong cửa sổ trên.",
            )
            contribution_chart(value)
            fundamentals = [r for r in value.get("fundamentals", []) if isinstance(r, dict)]
            if fundamentals:
                para("Dữ liệu tài chính qua các kỳ", "Heading3")
                periods = sorted(
                    {
                        (
                            str(r.get("period_end", ""))[:10],
                            str(r.get("period_type", "Chưa xác minh")),
                        )
                        for r in fundamentals
                    },
                    reverse=True,
                )[:5]
                metric_names = list(dict.fromkeys(str(r.get("metric", "")) for r in fundamentals))
                preferred = [
                    m
                    for m in metric_names
                    if any(
                        term in m.lower()
                        for term in (
                            "doanh thu",
                            "lợi nhuận",
                            "tổng tài sản",
                            "vốn chủ sở hữu",
                            "roe",
                            "p/e",
                            "p/b",
                            "ebitda",
                            "lưu chuyển tiền",
                        )
                    )
                ]
                key_lines = [
                    next((m for m in metric_names if term in m.lower()), None) for term in KEY_LINES
                ]
                key_lines = [m for m in dict.fromkeys(key_lines) if m]
                displayed = (key_lines or preferred or metric_names)[:12]
                rows = [["Chỉ tiêu / đơn vị", *[f"{end} ({kind})" for end, kind in periods]]]
                for metric in displayed:
                    metric_rows = [r for r in fundamentals if str(r.get("metric", "")) == metric]
                    units = sorted({str(r["unit"]) for r in metric_rows if r.get("unit")})
                    values = [
                        r.get("value")
                        for r in metric_rows
                        if isinstance(r.get("value"), int | float)
                    ]
                    billions = units == ["VND"] and values and min(abs(v) for v in values) >= 1e8
                    if billions:
                        metric_rows = [
                            {**r, "value": r["value"] / 1e9}
                            if isinstance(r.get("value"), int | float)
                            else r
                            for r in metric_rows
                        ]
                        units = ["tỷ VND"]
                    rows.append(
                        [
                            f"{metric} ({', '.join(units) or 'Chưa xác minh'})",
                            *[
                                number(
                                    next(
                                        (
                                            r.get("value")
                                            for r in reversed(metric_rows)
                                            if str(r.get("period_end", ""))[:10] == period
                                            and str(r.get("period_type", "Chưa xác minh"))
                                            == period_type
                                        ),
                                        None,
                                    )
                                )
                                for period, period_type in periods
                            ],
                        ]
                    )
                table(rows, [6 * cm] + [11.7 * cm / len(periods)] * len(periods))
                para(
                    f"Trích {len(displayed)}/{len(metric_names)} chỉ tiêu "
                    f"và {len(periods)} kỳ mới nhất. "
                    "Kỳ năm và quý được ghi theo metadata nguồn."
                )
                source_caption(fundamentals)
            breakdown = value.get("breakdown", value.get("composite", {}))
            for component in ("FA", "TA"):
                detail = breakdown.get(component, {}).get(
                    "detail", value.get(component.lower(), {})
                )
                metrics = [
                    (name, row)
                    for name, row in detail.items()
                    if not name.startswith("_") and isinstance(row, dict)
                ]
                if metrics:
                    para(f"Chỉ tiêu {component}", "Heading3")
                    selected = metrics if symbol else metrics[:5]
                    rows = [
                        [
                            "Chỉ tiêu",
                            "Giá trị gốc",
                            "Kỳ / phiên",
                            "Điểm (trước chặn)",
                            "Trọng số",
                            "Đóng góp / lý do",
                        ]
                    ]
                    for name, row in selected:
                        before = row.get("score_before_margin_cap")
                        rows.append(
                            [
                                metric_label(name),
                                raw_value(row.get("raw", row.get("value")), row.get("unit")),
                                row.get("period") or row.get("session") or "—",
                                number(row.get("score"))
                                + (f" ({number(before)})" if before is not None else ""),
                                number(row.get("weight")),
                                row.get("reason") or number(row.get("weighted_contribution")),
                            ]
                        )
                    table(rows, [4.2 * cm, 2.4 * cm, 2 * cm, 2.2 * cm, 1.6 * cm, 5.6 * cm], True)
                    if len(metrics) > len(selected):
                        para(
                            f"Hiển thị {len(selected)}/{len(metrics)} chỉ tiêu; "
                            "PDF từng mã chứa đầy đủ."
                        )
            news_detail = breakdown.get("NEWS", {}).get("detail", value.get("news", {}))
            items = news_detail.get("items", []) if isinstance(news_detail, dict) else news_detail
            if items:
                para("Tin tức và sự kiện", "Heading3")
                for item in items[: 10 if symbol else 3]:
                    para(f"{item.get('published_at', '')}: {item.get('title', '')}")
                    para(
                        f"Sự kiện: {EVENTS.get(item.get('event_type'), 'chưa phân loại')}; "
                        f"độ tin cậy: {number(item.get('confidence'))}; "
                        f"điểm: {number(item.get('sentiment_score'))}. "
                        f"{item.get('url') or item.get('link_note') or ''}"
                    )
                source_caption(value.get("news", []))
            provenance = value.get("provenance", {})
            if provenance:
                para("Truy xuất dữ liệu", "Heading3")
                for name, record in provenance.items():
                    if isinstance(record, list):
                        para(
                            f"{name}: {len(record)} bản ghi; "
                            f"ID đầu: {', '.join(map(str, record[:8]))}"
                        )
                    else:
                        para(f"{name}: {record}")
            sources = sorted(
                {
                    str(row.get("source_url"))
                    for section in ("prices", "fundamentals", "news")
                    for row in value.get(section, [])
                    if isinstance(row, dict) and row.get("source_url")
                }
            )
            for source in sources[:8]:
                para(f"Nguồn: {source}")
    if kind == "backtest" and payload.get("backtest_result"):
        from backend.app.reports.backtest_pdf import backtest_section

        backtest_section(payload["backtest_result"], para, table, image, number, cm)
    for key in ("sources", "provenance", "input_record_ids", "backtest", "limitations", "reasons"):
        if payload.get(key):
            para(key, "Heading2")
            para(json.dumps(payload[key], ensure_ascii=False, default=str, indent=2))
    if flags_seen:
        para("Chú giải cờ cảnh báo", "Heading2")
        for code in sorted(flags_seen):
            label, meaning = flag_text(code)
            para(f"{code} – {label}: {meaning}")
    if kind in ("ranking", "summary"):
        para("Phương pháp và hạn chế", "Heading2")
        for line in (
            "Điểm theo thang 0–100 là mức đáp ứng tiêu chí cấu hình, mức đánh giá theo phân vị "
            "của S thực tế; không dùng ngôn ngữ mua/bán.",
            "Thiếu dữ liệu không bị tính là 0 và không phân bổ lại trọng số: mã thiếu nằm ở "
            "bảng dữ liệu chưa đủ kèm lý do.",
            "Không look-ahead: chỉ dùng dữ liệu đã biết tại mốc cắt; BCTC theo ngày có hiệu lực.",
            "NEWS gần như không phân biệt được các mã (nguồn chủ yếu là tin công bố thông tin, "
            "không có link bài).",
            "Backtest trên dữ liệu thật chưa chạy được vì thiếu lịch sử rổ VN30 đã xác minh; "
            "chưa có bằng chứng điểm có sức dự báo.",
            "Chi tiết công thức, ngưỡng và lý do: METHODOLOGY.md.",
        ):
            para("• " + line)
    para("Tuyên bố miễn trừ trách nhiệm", "Heading2")
    para(DISCLAIMER)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Vietnamese", 7)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(
            1.5 * cm,
            0.8 * cm,
            f"Ngày: {payload.get('as_of_date', '—')} | "
            f"Tạo: {created_at:%Y-%m-%d %H:%M} UTC | "
            f"Scoring: {scoring_version} | "
            f"config {str(payload.get('config_hash', '—'))[:12]}",
        )
        canvas.drawString(
            1.5 * cm, 0.45 * cm, "Không phải khuyến nghị đầu tư; điểm không phải xác suất tăng giá."
        )
        canvas.drawRightString(19.5 * cm, 0.8 * cm, f"Trang {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(
        str(path),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=KIND_TITLE.get(kind, KIND_TITLE["ranking"]),
        author="VN30 Investment Opportunity Analyzer",
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return path
