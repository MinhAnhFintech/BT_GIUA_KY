"""AI Insights cho một mã: chỉ số sentiment tin tức, tin nổi bật, từ khoá và báo cáo thường niên đã bóc tách."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories import InsightRepository
from app.services import ai_service as ai
from app.services.analysis_service import StockAnalysisService

TZ = ZoneInfo(settings.TIMEZONE)
# Điểm sentiment trung bình vượt ngưỡng này mới coi là nghiêng hẳn về một phía
TONE_THRESHOLD = 0.15


class InsightService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = InsightRepository(db)
        self.analysis = StockAnalysisService(db)

    def insights(self, ticker: str, days: int = 90) -> dict[str, Any]:
        stock = self.analysis.get_stock(ticker)
        since = datetime.now(TZ) - timedelta(days=days)
        rows = self.repo.get_recent_news(stock.id, since=since, limit=200)
        news = [
            {
                "title": n.title,
                "summary": n.summary,
                "url": n.url,
                "source": n.source,
                "published_at": n.published_at,
                "sentiment_label": n.sentiment_label.value if n.sentiment_label else None,
                "sentiment_score": n.sentiment_score,
                "is_disclosure": ai.is_disclosure_title(n.title),
            }
            for n in rows
        ]

        scored = [n for n in news if n["sentiment_label"]]
        counts = {label: sum(n["sentiment_label"] == label for n in scored) for label in ai.LABELS}
        avg = round(sum(n["sentiment_score"] or 0 for n in scored) / len(scored), 3) if scored else None

        # Tin nổi bật: có tín hiệu rõ (không trung lập), ưu tiên điểm mạnh rồi mới đến tin mới
        highlights = sorted(
            (n for n in scored if n["sentiment_label"] != "NEUTRAL"),
            key=lambda n: (-abs(n["sentiment_score"] or 0), -n["published_at"].timestamp()),
        )[:8]

        exclude = {stock.ticker}
        for name in (stock.short_name, stock.company_name):
            exclude |= {w for w in (name or "").lower().replace(",", " ").split() if len(w) > 1}
        keywords = ai.extract_keywords(
            [(ai._join(n["title"], n["summary"]), n["sentiment_score"]) for n in news if not n["is_disclosure"]],
            exclude=exclude,
        )

        reports = [r for r in self.repo.get_completed_annual_reports(stock.id) if r.extracted_data]
        annual = None
        if reports:
            report = reports[-1]  # năm mới nhất
            data = report.extracted_data
            annual = {
                "year": report.year,
                "source_url": report.source_url,
                "page_count": data.get("page_count"),
                "word_count": data.get("word_count"),
                "ocr_pages": data.get("ocr_pages", []),
                "vision": data.get("vision", []),
                "risks": data.get("risks", []),
                "revenue_plan": data.get("revenue_plan"),
                "themes": data.get("themes", []),
                # Xu hướng chủ đề qua các năm: chỉ các báo cáo đã có phần chủ đề (miner >= 1.1)
                "theme_trend": [
                    {"year": r.year, "values": {t["key"]: t["per_10k_words"] for t in r.extracted_data["themes"]}}
                    for r in reports
                    if r.extracted_data.get("themes")
                ],
                "warnings": data.get("warnings", []),
                "extracted_at": report.updated_at,
            }

        return {
            "ticker": stock.ticker,
            "days": days,
            "sentiment": {
                "count": len(scored),
                "positive": counts["POSITIVE"],
                "negative": counts["NEGATIVE"],
                "neutral": counts["NEUTRAL"],
                "average_score": avg,
                "tone": _tone(avg),
                "weekly": _weekly(scored),
            },
            "highlights": highlights,
            "news": news[:60],
            "keywords": keywords,
            "annual_report": annual,
            "model": {
                "name": settings.SENTIMENT_MODEL,
                "method": "PhoBERT + luật cho tin công bố thông tin + từ điển thuật ngữ tài chính",
                "holdout_accuracy": 0.84,
                "baseline_accuracy": 0.71,
            },
        }


def _tone(avg: float | None) -> str | None:
    if avg is None:
        return None
    if avg >= TONE_THRESHOLD:
        return "TÍCH CỰC"
    if avg <= -TONE_THRESHOLD:
        return "TIÊU CỰC"
    return "TRUNG LẬP"


def _weekly(scored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Số tin tích cực / tiêu cực / trung lập theo tuần (thứ 2 đầu tuần, giờ VN)."""
    buckets: dict[str, dict[str, Any]] = {}
    for n in scored:
        local = n["published_at"].astimezone(TZ).date()
        week = (local - timedelta(days=local.weekday())).isoformat()
        b = buckets.setdefault(week, {"week_start": week, "positive": 0, "negative": 0, "neutral": 0, "_s": []})
        b[n["sentiment_label"].lower()] += 1
        b["_s"].append(n["sentiment_score"] or 0)
    result = []
    for week in sorted(buckets):
        b = buckets[week]
        scores = b.pop("_s")
        result.append({**b, "average_score": round(sum(scores) / len(scores), 3)})
    return result
