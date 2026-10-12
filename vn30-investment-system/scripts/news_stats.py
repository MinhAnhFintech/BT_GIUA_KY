"""One consistent news funnel (DB -> window -> dedup -> scored) and NEWS's share of S.

  python -m scripts.news_stats --snapshot data/snapshots/vn30-2026-10-09.zip [--as-of ...]

Every count states its unit (distinct news row vs symbol-news pair) so figures from
different stages are never compared on different denominators. Prints the tables and writes
them to docs/NEWS_STATS.md (VCI-derived, git-ignored; METHODOLOGY.md keeps rules only), with
the items whose label changed when abbreviations started being expanded (rule_based_v4).
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import statistics
import sys
import tempfile
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.news_stats")
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 10))
    parser.add_argument("--examples", type=int, default=0, help="print N ineligible titles")
    parser.add_argument(
        "--out", type=Path, default=Path("docs/NEWS_STATS.md"), help="git-ignored output"
    )
    args = parser.parse_args(argv)
    from scripts.rank import _open_snapshot

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "vn30.sqlite3"
        if args.snapshot.suffix == ".sqlite3":  # a live DB: consistent copy via backup API
            source, target = sqlite3.connect(args.snapshot), sqlite3.connect(path)
            source.backup(target)
            source.close(), target.close()
        else:
            _open_snapshot(args.snapshot, Path(tmp))
        os.environ["VN30_DB_PATH"] = str(path)
        from backend.app.analysis.service import analyze_cached
        from backend.app.core.config import load_settings
        from backend.app.data import store

        settings = load_settings()
        window = settings.data_requirements["news_window_days"]
        cutoff = datetime.combine(args.as_of, time.max, ZoneInfo("Asia/Ho_Chi_Minh"))
        cutoff_utc = cutoff.astimezone(UTC).replace(tzinfo=None).isoformat(sep=" ")
        start_utc = (
            (cutoff - timedelta(days=window)).astimezone(UTC).replace(tzinfo=None).isoformat(" ")
        )
        db = sqlite3.connect(path)
        rows = db.execute(
            "select symbols, url, available_at, published_at from news_items"
        ).fetchall()
        db.close()
        known = [r for r in rows if r[2] <= cutoff_utc]
        in_window = [r for r in known if r[3] >= start_utc]
        selection = [{"symbol": s.symbol, "sector": s.sector} for s in settings.universe.selected]
        result = analyze_cached(selection, args.as_of, settings)
        items, v3_scores = _all_items(settings, result["known_at"], window)
        ineligible = [i for i in items if not i["eligible"]]
        store.engine.dispose()

    def pairs(items):
        return sum(len(__import__("json").loads(r[0])) for r in items)

    totals: dict[str, int] = {}
    status: dict[str, int] = {}
    for stock in result["stocks"]:
        news = stock["breakdown"]["NEWS"]
        flags = [f for f in stock["flags"] if f in ("NO_NEWS", "NO_RELEVANT_NEWS")]
        key = flags[0] if flags else ("có tin được tính" if news["score"] is not None else "thiếu")
        status[key] = status.get(key, 0) + 1
        for name, value in ((news.get("detail") or {}).get("counts") or {}).items():
            totals[name] = totals.get(name, 0) + value
    main_rows = result["main_ranking"]
    weights = settings.scoring["weights"]
    spread = {
        c: statistics.pstdev([r[f"{c.lower()}_score"] * weights[c] for r in main_rows])
        for c in ("FA", "TA", "NEWS")
    }
    news_scores = [r["news_score"] for r in main_rows]
    no_news = (result.get("sensitivity") or {}).get("sets", {}).get("no_news_60_40_0", {})
    lines = [
        f"| Bước (as_of {args.as_of}, cửa sổ {window} ngày) | Đơn vị | Số |",
        "|---|---|---|",
        f"| Tin lưu trong DB (mọi thời điểm) | dòng tin | {len(rows)} |",
        f"| … đã biết tại mốc cắt | dòng tin | {len(known)} |",
        f"| … đăng trong cửa sổ | dòng tin | {len(in_window)} |",
        f"| … quy về cặp (mã, tin) | cặp mã–tin | {pairs(in_window)} |",
        f"| Đưa vào chấm (30 mã) | cặp mã–tin | {totals.get('fetched_in_window', 0)} |",
        f"| Trùng tiêu đề (bị gộp) | cặp mã–tin | {totals.get('duplicates', 0)} |",
        f"| Không tiêu đề / không ngày / quá cũ | cặp mã–tin | "
        f"{totals.get('no_title', 0)} / {totals.get('no_date', 0)} / "
        f"{totals.get('not_fresh', 0)} |",
        f"| Được phân tích | cặp mã–tin | {totals.get('analyzed', 0)} |",
        f"| … đủ điều kiện tính điểm | cặp mã–tin | {totals.get('eligible', 0)} |",
        f"| … trong đó trung lập (chỉ khớp sự kiện) | cặp mã–tin | "
        f"{totals.get('eligible_neutral', 0)} |",
        f"| … trong đó có giọng điệu (tích cực/tiêu cực) | cặp mã–tin | "
        f"{totals.get('eligible_with_tone', 0)} |",
        f"| … không đủ điều kiện | cặp mã–tin | {totals.get('ineligible', 0)} |",
        f"| … có link bài | cặp mã–tin | {totals.get('with_link', 0)} |",
        "",
        "Trạng thái NEWS của 30 mã: "
        + ", ".join(f"{k} {v}" for k, v in sorted(status.items()))
        + ".",
        "",
        f"Phân tán đóng góp vào S trong bảng chính ({len(main_rows)} mã), độ lệch chuẩn của "
        "trọng số × điểm: "
        + ", ".join(f"{c} {v:.2f}" for c, v in spread.items())
        + f" điểm S. Điểm NEWS: {sum(s == 50 for s in news_scores)}/{len(news_scores)} mã đúng "
        f"50, khoảng {min(news_scores):.1f}–{max(news_scores):.1f}. Bỏ NEWS (60/40/0): Spearman "
        f"{no_news.get('spearman_vs_base', float('nan')):.3f}, top 5 trùng "
        f"{no_news.get('top5_overlap', '—')}/5.",
    ]
    lines += ["", "Tin được phân tích nhưng không được tính, theo lý do và dạng tiêu đề:", ""]
    lines += ["| Lý do | Dạng tiêu đề | Số tin |", "|---|---|---|"]
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in ineligible:
        groups.setdefault((item["reason"], _kind(item["title"])), []).append(item)
    for (reason, kind), group in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"| {reason} | {kind} | {len(group)} |")
    lines += _abbreviation_impact(settings, items, v3_scores, result)
    if args.examples:
        lines += ["", "Ví dụ:"]
        for item in _spread(groups, args.examples):
            lines.append(
                f"- {item['symbol']} {item['published_at'][:10]} [{_kind(item['title'])}] "
                f"{item['title']} (record {item['record_id']})"
            )
    text = "\n".join(lines)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"# Thống kê tin (dữ liệu VCI, nội bộ, không commit)\n\nTạo bằng `python -m "
        f"scripts.news_stats --snapshot {args.snapshot.as_posix()} --as-of {args.as_of}` "
        f"với {settings.scoring['version']} ({settings.scoring['news']['method']}).\n\n"
    )
    args.out.write_text(header + text + "\n", encoding="utf-8")
    print(f"\n-> {args.out}")
    return 0


def _v3_news_config(scoring: dict) -> dict:
    """rule_based_v3 rebuilt from the current terms: no abbreviation expansion, and the two
    spellings v3 listed ("hđqt" as a governance term, "thành viên hđqt" as a role)."""
    import copy

    old = copy.deepcopy(scoring)
    news = old["news"]
    news.pop("abbreviations", None)
    news["events"]["governance"]["terms"].append("hđqt")
    news["events"]["senior_personnel"]["requires_any"].append("thành viên hđqt")
    return old


def _abbreviation_impact(settings, items, v3_scores, result) -> list[str]:
    """Items whose event label or eligibility changed from v3 to v4, and NEWS per symbol."""
    from backend.app.analysis.news import classify_event

    v3 = _v3_news_config(settings.scoring)["news"]
    changed = []
    for item in items:
        old_event = classify_event(item["title"], v3["events"])[0]
        if old_event != item["event_type"]:
            changed.append((item, old_event))
    current = {s["symbol"]: s["news_score"] for s in result["stocks"]}
    moved = {s: (v3_scores[s], current.get(s)) for s in v3_scores if v3_scores[s] != current.get(s)}
    lines = [
        "",
        f"## Ảnh hưởng của chuẩn hóa viết tắt ({settings.scoring['version']} so với v3)",
        "",
        f"Tin đổi nhãn sự kiện: {len(changed)} / {len(items)} cặp mã–tin được phân tích. "
        f"Mã đổi điểm NEWS: {len(moved)}"
        + (": " + ", ".join(f"{s} {a}→{b}" for s, (a, b) in sorted(moved.items())) if moved else "")
        + ".",
        "",
    ]
    if changed:
        lines += [
            "| Mã | Ngày | v3 | v4 | Tiêu đề (nguồn) | Văn bản quy tắc đọc |",
            "|---|---|---|---|---|---|",
        ]
        for item, old_event in sorted(
            changed, key=lambda c: (c[0]["symbol"], c[0]["published_at"])
        ):
            lines.append(
                f"| {item['symbol']} | {item['published_at'][:10]} | {old_event} | "
                f"{item['event_type']} | {item['title']} | {item.get('normalized_title') or '='} |"
            )
    return lines


# Recurring disclosure headline types (first match wins); "khác" otherwise.
KINDS = (
    ("giao dịch với bên liên quan", ("bên có liên quan", "người có liên quan", "bên liên quan")),
    ("thay đổi nhân sự", ("nhân sự", "thay đổi người", "người phụ trách", "thành viên")),
    ("điều lệ / quy chế / giấy phép", ("điều lệ", "quy chế", "giấy phép", "giấy chứng nhận")),
    ("báo cáo định kỳ / tài liệu", ("báo cáo", "tài liệu", "giải trình", "công văn")),
    ("chứng khoán / lưu ký / niêm yết", ("lưu ký", "niêm yết", "chứng quyền", "vsdc", "vsd")),
    ("hợp đồng / thỏa thuận", ("thỏa thuận", "ký kết")),
    ("thông báo chung", ("thông báo", "cbtt", "công bố thông tin")),
)


def _kind(title: str) -> str:
    text = title.lower()
    return next((name for name, terms in KINDS if any(t in text for t in terms)), "khác")


def _spread(groups, count):
    """Up to ``count`` examples taken round-robin across groups (largest first)."""
    ordered = [items for _, items in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
    picked, i = [], 0
    while len(picked) < count and any(i < len(items) for items in ordered):
        picked += [items[i] for items in ordered if i < len(items)]
        i += 1
    return picked[:count]


def _all_items(settings, known_at: str, window: int) -> tuple[list[dict], dict]:
    """Every analysed item, scored exactly as the run did (no truncation), and each symbol's
    item-level NEWS score under the rebuilt v3 rules (None when not computable)."""
    from backend.app.analysis.news import score_news
    from backend.app.data.store import get_news

    cutoff = datetime.fromisoformat(known_at)
    source = settings.sources["provider_source"]
    v3 = _v3_news_config(settings.scoring)
    out, v3_scores = [], {}
    for stock in settings.universe.selected:
        news = get_news([stock.symbol], window, known_at=cutoff, source=source)
        if news is None or news.empty:
            continue
        result = score_news(news, settings.scoring, cutoff, max_items=None)
        out += [{"symbol": stock.symbol, **item} for item in result.breakdown.get("items", [])]
        old = score_news(news, v3, cutoff, max_items=None)
        if old.score != result.score:
            v3_scores[stock.symbol] = old.score
    return out, v3_scores


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
