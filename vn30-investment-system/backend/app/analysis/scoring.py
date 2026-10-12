"""Composite scoring, ranking, percentile tiers and weight sensitivity."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from backend.app.analysis.fa import FAResult
from backend.app.analysis.news import NewsResult, score_news
from backend.app.analysis.ta import TAResult

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "Công cụ hỗ trợ phân tích, không phải khuyến nghị đầu tư. "
    "Điểm không đại diện cho xác suất tăng giá hoặc tỷ suất lợi nhuận dự kiến."
)
COMPONENTS = ("FA", "TA", "NEWS")


@dataclass(frozen=True)
class CompositeScore:
    """Full composite score with component breakdown."""

    symbol: str
    sector: str
    fa_result: FAResult
    ta_result: TAResult
    news_result: NewsResult
    total_score: float | None
    status: str
    reasons: list[str]
    breakdown: dict[str, Any]
    data_completeness: float = 0.0
    flags: list[str] = field(default_factory=list)


def score_news_component(
    news: pd.DataFrame | None,
    check: Any,
    config: dict[str, Any],
    cutoff: datetime,
) -> NewsResult:
    """NEWS with principle 3: NO_NEWS (checked, nothing relevant) differs from missing.

    ``check`` is the latest completed source query (SourceFetch kind news_check) known at
    ``cutoff``. No check, or one older than ``check_max_age_days``, means the source state
    is unknown -> INSUFFICIENT_DATA. A fresh check with no relevant item scores
    ``neutral_score`` with flag NO_NEWS.
    """
    news_config = config.get("news", config)
    neutral = float(news_config.get("neutral_score", 50))
    max_age = timedelta(days=news_config.get("check_max_age_days", 7))
    if check is None:
        return NewsResult(
            None, "INSUFFICIENT_DATA", ["Nguồn tin chưa được kiểm tra hoặc lỗi"], {"flags": []}
        )
    checked_at = pd.Timestamp(check.fetched_at)
    checked_at = checked_at.tz_localize("UTC") if checked_at.tzinfo is None else checked_at
    if cutoff - checked_at.to_pydatetime() > max_age:
        return NewsResult(
            None,
            "INSUFFICIENT_DATA",
            [f"Lần kiểm tra nguồn tin gần nhất ({checked_at.date()}) quá cũ"],
            {"flags": [], "checked_at": checked_at.isoformat()},
        )
    meta = {"checked_at": checked_at.isoformat(), "check_status": check.unit_metadata.get("status")}
    result = score_news(news, config, cutoff) if news is not None and not news.empty else None
    if result is not None and result.score is not None:
        return NewsResult(
            result.score,
            "COMPLETE",
            result.reasons,
            {**result.breakdown, **meta, "flags": []},
        )
    flag = "NO_NEWS" if result is None else "NO_RELEVANT_NEWS"
    detail = result.breakdown if result is not None else {}
    return NewsResult(
        neutral,
        "COMPLETE",
        [
            "Không có tin trong cửa sổ: điểm trung tính 50"
            if flag == "NO_NEWS"
            else "Có tin nhưng không tin nào đủ liên quan/độ tin cậy: điểm trung tính 50"
        ],
        {**detail, **meta, "final_score": neutral, "flags": [flag]},
    )


def _coverage(result: Any) -> float:
    summary = (result.breakdown or {}).get("_summary", {})
    if result.score is not None:
        return 1.0
    return float(summary.get("total_weight_covered", 0.0))


def compute_composite_score(
    symbol: str,
    sector: str,
    fa_result: FAResult,
    ta_result: TAResult,
    news_result: NewsResult,
    weights: dict[str, float],
) -> CompositeScore:
    """S = w_FA*FA + w_TA*TA + w_NEWS*NEWS only when all three are COMPLETE.

    Missing components give PARTIAL_ANALYSIS/INSUFFICIENT_DATA with S = None; weights are
    never redistributed. data_completeness = sum_c w_c x (share of component c's
    sub-weights that have data) x 100; a NO_NEWS check counts as complete NEWS.
    """
    reasons: list[str] = []
    components = {"FA": fa_result, "TA": ta_result, "NEWS": news_result}
    breakdown: dict[str, Any] = {"weights": weights, "disclaimer": DISCLAIMER}
    flags: set[str] = set()
    completeness = 0.0
    for name, result in components.items():
        breakdown[name] = {
            "score": result.score,
            "status": result.status,
            "weight": weights.get(name, 0),
            "reasons": result.reasons,
            "detail": result.breakdown,
        }
        detail = result.breakdown or {}
        flags.update(detail.get("_summary", {}).get("flags", []))
        flags.update(detail.get("flags", []))
        completeness += weights.get(name, 0) * _coverage(result)
        if result.status != "COMPLETE":
            reasons.extend(f"[{name}] {r}" for r in result.reasons)
    if all(r.status == "COMPLETE" and r.score is not None for r in components.values()):
        total = max(0.0, min(100.0, sum(components[n].score * weights[n] for n in COMPONENTS)))
        status = "COMPLETE"
        breakdown["contributions"] = {
            n: round(components[n].score * weights[n], 4) for n in COMPONENTS
        }
    elif all(r.score is None and _coverage(r) == 0 for r in components.values()):
        total, status = None, "INSUFFICIENT_DATA"
        reasons.append("Không thành phần nào có dữ liệu")
    else:
        total, status = None, "PARTIAL_ANALYSIS"
        missing = [n for n, r in components.items() if r.status != "COMPLETE"]
        reasons.append(
            f"Thiếu thành phần: {', '.join(missing)}. Không phân bổ lại trọng số theo quy tắc."
        )
    completeness = round(100.0 * completeness, 2)
    breakdown.update(
        total_score=round(total, 4) if total is not None else None,
        status=status,
        data_completeness=completeness,
        flags=sorted(flags),
    )
    return CompositeScore(
        symbol,
        sector,
        fa_result,
        ta_result,
        news_result,
        round(total, 4) if total is not None else None,
        status,
        reasons,
        breakdown,
        completeness,
        sorted(flags),
    )


@dataclass(frozen=True)
class RankingEntry:
    """One entry in the ranking table."""

    rank: int
    symbol: str
    sector: str
    fa_score: float | None
    ta_score: float | None
    news_score: float | None
    total_score: float | None
    status: str
    reasons: list[str]
    data_completeness: float = 0.0
    flags: list[str] = field(default_factory=list)
    percentile: float | None = None
    tier: str | None = None
    sector_rank: int | None = None


def percentile_tier(percentile: float, tiers: list[dict[str, Any]]) -> str:
    for tier in sorted(tiers, key=lambda t: -t["min_percentile"]):
        if percentile >= tier["min_percentile"]:
            return tier["label"]
    return tiers[-1]["label"]


def rank_stocks(
    scores: list[CompositeScore],
    tiers: list[dict[str, Any]] | None = None,
) -> tuple[list[RankingEntry], list[RankingEntry]]:
    """Main table: COMPLETE stocks by S (ties by symbol). Secondary: the rest with reasons.

    percentile = 100 x (n - rank) / (n - 1) of S among main-table stocks; the tier label is
    taken from that realised percentile, not from fixed score thresholds.
    """
    complete = sorted(
        (s for s in scores if s.status == "COMPLETE" and s.total_score is not None),
        key=lambda s: (-s.total_score, s.symbol),
    )
    incomplete = sorted(
        (s for s in scores if not (s.status == "COMPLETE" and s.total_score is not None)),
        key=lambda s: s.symbol,
    )
    n = len(complete)
    sector_counts: dict[str, int] = {}
    main = []
    for index, s in enumerate(complete):
        sector_counts[s.sector] = sector_counts.get(s.sector, 0) + 1
        percentile = round(100.0 * (n - 1 - index) / (n - 1), 2) if n > 1 else 100.0
        main.append(
            RankingEntry(
                index + 1,
                s.symbol,
                s.sector,
                s.fa_result.score,
                s.ta_result.score,
                s.news_result.score,
                s.total_score,
                s.status,
                s.reasons,
                s.data_completeness,
                s.flags,
                percentile,
                percentile_tier(percentile, tiers) if tiers else None,
                sector_counts[s.sector],
            )
        )
    secondary = [
        RankingEntry(
            0,
            s.symbol,
            s.sector,
            s.fa_result.score,
            s.ta_result.score,
            s.news_result.score,
            s.total_score,
            s.status,
            s.reasons,
            s.data_completeness,
            s.flags,
        )
        for s in incomplete
    ]
    return main, secondary


def _ranks(values: dict[str, float]) -> dict[str, int]:
    order = sorted(values, key=lambda k: (-values[k], k))
    return {symbol: i + 1 for i, symbol in enumerate(order)}


def weight_sensitivity(
    scores: list[CompositeScore], weight_sets: dict[str, dict[str, float]], base: str
) -> dict[str, Any]:
    """Re-rank the main-table stocks under alternative FA/TA/NEWS weights.

    Same eligible set for every weight set, so differences come only from the weights.
    Reports Spearman rho vs ``base``, top-5/top-10 overlap and each stock's max rank shift.
    """
    eligible = [s for s in scores if s.status == "COMPLETE" and s.total_score is not None]
    if len(eligible) < 2:
        return {"stocks": len(eligible), "sets": {}, "per_stock": {}}
    ranks = {}
    for name, weights in weight_sets.items():
        values = {
            s.symbol: sum(
                getattr(s, f"{c.lower()}_result").score * weights.get(c, 0) for c in COMPONENTS
            )
            for s in eligible
        }
        ranks[name] = _ranks(values)
    base_ranks = ranks[base]
    symbols = sorted(base_ranks)
    base_vector = np.array([base_ranks[s] for s in symbols], dtype=float)
    top = lambda r, k: {s for s, v in r.items() if v <= k}  # noqa: E731
    sets = {}
    for name, rank in ranks.items():
        vector = np.array([rank[s] for s in symbols], dtype=float)
        rho = float(np.corrcoef(base_vector, vector)[0, 1]) if len(symbols) > 2 else 1.0
        sets[name] = {
            "weights": weight_sets[name],
            "spearman_vs_base": round(rho, 4),
            "top5_overlap": len(top(rank, 5) & top(base_ranks, 5)),
            "top10_overlap": len(top(rank, 10) & top(base_ranks, 10)),
            "max_rank_shift": int(max(abs(rank[s] - base_ranks[s]) for s in symbols)),
        }
    per_stock = {}
    for s in symbols:
        shift = max(abs(ranks[name][s] - base_ranks[s]) for name in ranks)
        per_stock[s] = {
            "ranks": {name: ranks[name][s] for name in ranks},
            "max_shift": shift,
            "stability": "ổn định" if shift <= 2 else "trung bình" if shift <= 5 else "nhạy",
        }
    return {"stocks": len(symbols), "base": base, "sets": sets, "per_stock": per_stock}
