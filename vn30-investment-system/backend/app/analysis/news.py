"""News sentiment scoring engine with rule-based classification."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NewsResult:
    """News score with full breakdown for transparency."""

    score: float | None
    status: str  # COMPLETE, PARTIAL_ANALYSIS, INSUFFICIENT_DATA
    reasons: list[str]
    breakdown: dict[str, Any]


def dedup_hash(title: str) -> str:
    """Generate a deduplication hash from normalized title."""
    normalized = re.sub(r"\s+", " ", title.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def title_similarity(title1: str, title2: str) -> float:
    """Simple Jaccard similarity between two titles."""
    words1 = set(re.sub(r"\s+", " ", title1.strip().lower()).split())
    words2 = set(re.sub(r"\s+", " ", title2.strip().lower()).split())
    if not words1 or not words2:
        return 0.0
    intersection = words1 & words2
    union = words1 | words2
    return len(intersection) / len(union)


def _contains(text: str, term: str) -> bool:
    """Whole-word, case-insensitive match so 'lỗ' does not match 'lỗi'."""
    pattern = r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)"
    return re.search(pattern, text.lower()) is not None


def normalize_title(title: str, abbreviations: dict[str, str] | None = None) -> str:
    """Text the keyword rules read: Unicode NFC, lower case, abbreviations expanded.

    Abbreviations (``news.abbreviations`` in config, e.g. "tgđ" -> "tổng giám đốc") are
    replaced as whole words, longest first so "tv hđqt" wins over "hđqt". Only the matching
    text changes; the stored and displayed title stays the source's own wording.
    """
    text = unicodedata.normalize("NFC", title).lower()
    if not abbreviations:
        return text
    keys = sorted((unicodedata.normalize("NFC", k).lower() for k in abbreviations), key=len)
    lookup = {unicodedata.normalize("NFC", k).lower(): v for k, v in abbreviations.items()}
    pattern = r"(?<!\w)(" + "|".join(re.escape(k) for k in reversed(keys)) + r")(?!\w)"
    return re.sub(pattern, lambda m: lookup[m.group(1)], text)


def event_matches(title: str, event_cfg: dict[str, Any]) -> list[str]:
    """Matched terms of one event, or [] when it does not apply.

    ``terms``: any one must match. ``requires_any`` (optional): a second group, one of which
    must also match (e.g. a personnel change *and* a senior role).
    """
    hits = [t for t in event_cfg.get("terms", []) if _contains(title, t)]
    if not hits:
        return []
    if "requires_any" in event_cfg:
        also = [t for t in event_cfg["requires_any"] if _contains(title, t)]
        return hits + also if also else []
    return hits


def classify_event(
    title: str, events_config: dict[str, Any], abbreviations: dict[str, str] | None = None
) -> tuple[str, float]:
    """Classify news event type and impact score.

    Args:
        title: News title string.
        events_config: Event classification config from scoring.yaml.
        abbreviations: ``news.abbreviations``; when given the title is normalized first.

    Returns:
        Tuple of (event_type, impact_score). The highest impact wins; on a tie the event
        listed first in config wins.
    """
    if abbreviations:
        title = normalize_title(title, abbreviations)
    best_event = "other"
    best_impact = events_config.get("other", {}).get("impact", 0.3)
    best_matched = False

    for event_type, event_cfg in events_config.items():
        if event_type == "other":
            continue
        if event_matches(title, event_cfg):
            impact = event_cfg.get("impact", 0.3)
            # A matched event beats "other" even at equal impact.
            if impact > best_impact or not best_matched:
                best_event = event_type
                best_impact = impact
                best_matched = True

    return best_event, best_impact


def score_sentiment(
    title: str,
    positive_terms: list[str],
    negative_terms: list[str],
    neutral_score: float = 50.0,
    sentiment_scale: float = 50.0,
    keyword_confidence: float = 0.25,
) -> tuple[float, float, str]:
    """Score sentiment of a news title using whole-word keyword matching.

    Args:
        title: News title.
        positive_terms: List of positive keywords.
        negative_terms: List of negative keywords.
        neutral_score: Base score for neutral news.
        sentiment_scale: Scale factor for sentiment adjustment.
        keyword_confidence: Confidence added per matched keyword (capped at 1).

    Returns:
        Tuple of (sentiment_score [0-100], confidence [0-1], direction).
    """
    pos_count = sum(1 for term in positive_terms if _contains(title, term))
    neg_count = sum(1 for term in negative_terms if _contains(title, term))

    total = pos_count + neg_count
    if total == 0:
        return neutral_score, 0.3, "neutral"

    # Net sentiment direction
    net = pos_count - neg_count
    confidence = min(1.0, total * keyword_confidence)  # More keywords = higher confidence

    if net > 0:
        adjustment = min(sentiment_scale, net * sentiment_scale * 0.5)
        return min(100.0, neutral_score + adjustment), confidence, "positive"
    elif net < 0:
        adjustment = min(sentiment_scale, abs(net) * sentiment_scale * 0.5)
        return max(0.0, neutral_score - adjustment), confidence, "negative"
    else:
        return neutral_score, confidence * 0.5, "mixed"


def compute_freshness_weight(
    published_at: datetime,
    as_of: datetime,
    half_life_days: float = 14.0,
) -> float:
    """Exponential decay weight based on news age.

    Args:
        published_at: When the news was published.
        as_of: Reference date for freshness calculation.
        half_life_days: Half-life in days for decay.

    Returns:
        Weight between 0 and 1.
    """
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=UTC)

    age_days = (as_of - published_at).total_seconds() / 86400.0

    if age_days < 0:
        return 0.0  # Future news rejected

    decay = math.exp(-math.log(2) * age_days / half_life_days)
    return max(0.0, min(1.0, decay))


def deduplicate_news(
    news_items: list[dict[str, Any]],
    similarity_threshold: float = 0.90,
) -> list[dict[str, Any]]:
    """Remove duplicate news items based on title similarity.

    Args:
        news_items: List of news item dicts with 'title' key.
        similarity_threshold: Minimum similarity to consider duplicate.

    Returns:
        Deduplicated list.
    """
    if not news_items:
        return []

    unique: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    for item in news_items:
        title = item.get("title", "")
        h = dedup_hash(title)

        if h in seen_hashes:
            continue

        # Check similarity with existing unique items
        is_dup = False
        for existing in unique:
            if title_similarity(title, existing.get("title", "")) >= similarity_threshold:
                is_dup = True
                break

        if not is_dup:
            seen_hashes.add(h)
            unique.append(item)

    return unique


def score_news(
    news_df: pd.DataFrame | None,
    config: dict[str, Any],
    as_of: datetime | None = None,
    max_items: int | None = 20,
) -> NewsResult:
    """Compute news score from news DataFrame.

    Args:
        news_df: DataFrame with news items (title, published_at/publish_time, url).
        config: News config section from scoring.yaml.
        as_of: Reference datetime for freshness calculation.

    Returns:
        NewsResult with score, status, reasons, and breakdown.
    """
    reasons: list[str] = []
    breakdown: dict[str, Any] = {}

    if news_df is None or (hasattr(news_df, "empty") and news_df.empty) or len(news_df) == 0:
        return NewsResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=["No news data available"],
            breakdown={},
        )

    if as_of is None:
        as_of = datetime.now(UTC)
    elif as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=UTC)

    news_config = config.get("news", config)
    half_life = news_config.get("half_life_days", 14)
    sim_threshold = news_config.get("similarity_threshold", 0.90)
    neutral_score = news_config.get("neutral_score", 50)
    sentiment_scale = news_config.get("sentiment_scale", 50)
    min_confidence = news_config.get("minimum_confidence", 0.50)
    positive_terms = news_config.get("positive_terms", [])
    negative_terms = news_config.get("negative_terms", [])
    events_config = news_config.get("events", {})
    abbreviations = news_config.get("abbreviations") or {}

    # Convert DataFrame to list of dicts
    news_items = news_df.to_dict("records")
    for item in news_items:
        item["title"] = item.get("title", item.get("news_title", item.get("newsTitle", "")))

    # Deduplicate
    original_count = len(news_items)
    news_items = deduplicate_news(news_items, sim_threshold)
    dedup_count = original_count - len(news_items)
    if dedup_count > 0:
        reasons.append(f"Removed {dedup_count} duplicate news items")

    if not news_items:
        return NewsResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=["All news items were duplicates"],
            breakdown={},
        )

    # Score each news item
    item_scores: list[dict[str, Any]] = []
    eligible_count = 0
    total_weight = 0.0
    weighted_sum = 0.0
    skipped = {"no_title": 0, "no_date": 0, "not_fresh": 0}

    for item in news_items:
        title = str(item.get("title", item.get("news_title", item.get("newsTitle", ""))))
        if not title.strip() or title in {"nan", "None"}:
            skipped["no_title"] += 1
            continue
        url = item.get("url", item.get("news_url"))
        # VCI company news carries no article link (news_source_link empty on 250/250 items
        # checked 2026-10-12); the stored text "None" is not a link and is never shown as one.
        url = None if url is None or str(url).strip() in {"", "None", "nan"} else str(url)

        # Parse published date
        pub_date = None
        for date_field in ["published_at", "publish_time", "publishTime", "pubDate"]:
            if date_field in item and item[date_field] is not None:
                try:
                    if isinstance(item[date_field], datetime):
                        pub_date = item[date_field]
                    elif isinstance(item[date_field], str):
                        pub_date = pd.to_datetime(item[date_field])
                    break
                except (ValueError, TypeError):
                    continue

        if pub_date is None or pd.isna(pub_date):
            skipped["no_date"] += 1
            continue

        if pub_date.tzinfo is None:
            pub_date = pub_date.replace(tzinfo=UTC)

        # Freshness weight
        freshness = compute_freshness_weight(pub_date, as_of, half_life)
        if freshness <= 0:
            skipped["not_fresh"] += 1
            continue

        # Keyword rules read the normalized text (NFC, lower case, abbreviations expanded).
        text = normalize_title(title, abbreviations)

        # Sentiment
        sentiment_score, confidence, direction = score_sentiment(
            text,
            positive_terms,
            negative_terms,
            neutral_score,
            sentiment_scale,
            news_config.get("keyword_confidence", 0.25),
        )

        # Event classification
        event_type, impact = classify_event(text, events_config)
        if direction == "neutral" and event_type != "other":
            # A company event without tone words is valid neutral evidence, not missing data.
            confidence = max(confidence, news_config.get("event_neutral_confidence", 0.3))

        # Combined item score
        item_weight = freshness * impact
        eligible = confidence >= min_confidence and item_weight > 0
        if eligible:
            eligible_count += 1
            weighted_sum += sentiment_score * item_weight
            total_weight += item_weight
        matched = {
            "positive": [t for t in positive_terms if _contains(text, t)],
            "negative": [t for t in negative_terms if _contains(text, t)],
            "event": event_matches(text, events_config.get(event_type, {})),
        }
        if eligible:
            reason = "Được tính"
        elif direction == "neutral" and event_type == "other":
            reason = "Không có từ khóa giọng điệu hay sự kiện doanh nghiệp"
        else:
            reason = f"Độ tin cậy {confidence:.2f} < ngưỡng {min_confidence:.2f}"

        expanded = text != unicodedata.normalize("NFC", title).lower()
        item_detail = {
            "title": title[:200],  # Truncate for storage
            # What the rules matched on, shown when an abbreviation was expanded.
            "normalized_title": text[:240] if expanded else None,
            "url": url,
            "link_note": None if url else "Nguồn không cung cấp link bài",
            # Traceability when the source gives no link: stored record id + the endpoint.
            "record_id": None if pd.isna(item.get("id")) else int(item["id"]),
            "source_url": item.get("source_url"),
            "published_at": pub_date.isoformat(),
            "sentiment_score": round(sentiment_score, 2),
            "confidence": round(confidence, 2),
            "direction": direction,
            "event_type": event_type,
            "impact": impact,
            "freshness": round(freshness, 4),
            "weight": round(item_weight, 4),
            "eligible": eligible,
            "matched_terms": matched,
            "reason": reason,
        }
        item_scores.append(item_detail)

    # Counts over every item (the item list below is truncated for payload size).
    eligible_items = [i for i in item_scores if i["eligible"]]
    counts = {
        "fetched_in_window": original_count,
        "duplicates": dedup_count,
        **skipped,
        "analyzed": len(item_scores),
        "eligible": len(eligible_items),
        "eligible_neutral": sum(i["direction"] == "neutral" for i in eligible_items),
        "eligible_with_tone": sum(i["direction"] != "neutral" for i in eligible_items),
        "ineligible": len(item_scores) - len(eligible_items),
        "with_link": sum(bool(i["url"]) for i in item_scores),
        "shown": len(item_scores[:max_items]),
    }

    if total_weight == 0 or not item_scores:
        return NewsResult(
            score=None,
            status="INSUFFICIENT_DATA",
            reasons=["No news items met confidence threshold"],
            breakdown={
                "items_analyzed": len(item_scores),
                "items_eligible": eligible_count,
                "counts": counts,
                "items": item_scores[:max_items],
            },
        )

    final_score = weighted_sum / total_weight
    final_score = max(0.0, min(100.0, final_score))

    breakdown = {
        "items_total": original_count,
        "items_after_dedup": len(news_items),
        "items_scored": eligible_count,
        "items_eligible": eligible_count,
        "total_weight": round(total_weight, 4),
        "final_score": round(final_score, 4),
        "counts": counts,
        "items": item_scores[:max_items],  # Limit items in breakdown; counts cover all items
    }

    status = "COMPLETE" if eligible_count >= 1 else "PARTIAL_ANALYSIS"

    return NewsResult(
        score=round(final_score, 4),
        status=status,
        reasons=reasons,
        breakdown=breakdown,
    )
