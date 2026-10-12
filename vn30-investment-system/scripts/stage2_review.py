"""Stage 2 review evidence (items 2-5) from one packaged snapshot, loaded once.

  python -m scripts.stage2_review --snapshot data/snapshots/vn30-2026-10-09.zip [--as-of 2026-10-10]

Writes docs/STAGE2_REVIEW.md (VCI-derived values: internal use, git-ignored):
  1. news sample (>= 15 items): title, link, event type, score, reason;
  2. threshold sensitivity: every absolute-threshold group shifted by +-10% / +-20% of its
     band width, Spearman / top-5 overlap / max rank shift vs the base ranking;
  3. full breakdowns (top stocks and the lowest) with what pulls S up or down, and the
     effect of each rule change since scoring-2.0.0 (Wilder ATR, margin peak cap);
  4. bank CIR: VCI ratio (used) vs statement-computed CIR, effect on FA and rank;
  5. P/B vs VCI: decomposition of every gap into price, share count and equity definition.

The inputs are read once (load_inputs); every variant is re-scored with score_inputs, which is
valid because variants change only thresholds, the ATR method or the volatile-margin rule, never
which indicators are valued.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIFTS = (-0.20, -0.10, 0.10, 0.20)


# --- helpers ------------------------------------------------------------------------------------


def _fmt(value, digits=2):
    if value is None:
        return "—"
    if isinstance(value, float | int):
        return f"{value:.{digits}f}"
    return str(value)


def _ranks(result: dict) -> dict[str, int]:
    return {row["symbol"]: row["rank"] for row in result["main_ranking"]}


def compare(base: dict, other: dict) -> dict:
    """Spearman over stocks ranked in both, top-5/10 overlap, max rank shift."""
    a, b = _ranks(base), _ranks(other)
    common = sorted(set(a) & set(b))
    n = len(common)
    # Re-rank inside the common set so the formula 1 - 6 sum d^2 / (n (n^2 - 1)) holds.
    ra = {s: i for i, s in enumerate(sorted(common, key=a.get), 1)}
    rb = {s: i for i, s in enumerate(sorted(common, key=b.get), 1)}
    d2 = sum((ra[s] - rb[s]) ** 2 for s in common)
    spearman = 1 - 6 * d2 / (n * (n * n - 1)) if n > 2 else float("nan")
    top = lambda r, k: {s for s, v in r.items() if v <= k}  # noqa: E731
    shifts = {s: abs(a[s] - b[s]) for s in common}
    mover = max(shifts, key=shifts.get) if shifts else None
    return {
        "spearman": spearman,
        "top5": len(top(a, 5) & top(b, 5)),
        "top10": len(top(a, 10) & top(b, 10)),
        "max_shift": shifts.get(mover, 0),
        "mover": mover,
        "status_changes": sorted(set(a) ^ set(b)),
    }


def shifted(rule: dict, delta: float) -> dict:
    width = rule["upper"] - rule["lower"]
    return {**rule, "lower": rule["lower"] + delta * width, "upper": rule["upper"] + delta * width}


def variant(settings, scoring=None, sector_metrics=None):
    return settings.model_copy(
        update={
            "scoring": scoring if scoring is not None else settings.scoring,
            "sector_metrics": sector_metrics
            if sector_metrics is not None
            else settings.sector_metrics,
        }
    )


def stage2_rules(settings):
    """scoring-2.0.0 behaviour: SMA ATR, no margin peak cap (same inputs)."""
    scoring = copy.deepcopy(settings.scoring)
    scoring["ta"]["atr_method"] = "sma"
    metrics = copy.deepcopy(settings.sector_metrics)
    metrics["volatile_margin"] = {**metrics["volatile_margin"], "enabled": False}
    return scoring, metrics


def cache_ta():
    """Memoize score_ta per (bars object, TA config): FA-only variants reuse TA results."""
    from backend.app.analysis import service

    original, memo = service.score_ta, {}

    def cached(df, config, **kwargs):
        key = (id(df), json.dumps(config["ta"], sort_keys=True))
        if key not in memo:
            memo[key] = original(df, config, **kwargs)
        return memo[key]

    service.score_ta = cached


# --- 1. news -------------------------------------------------------------------------------------


def news_sample(result: dict, minimum: int = 20) -> tuple[list[dict], dict]:
    items = []
    for stock in result["stocks"]:
        detail = stock["breakdown"]["NEWS"].get("detail") or {}
        for item in detail.get("items", []):
            items.append({"symbol": stock["symbol"], **item})
    # Spread over outcomes: tone words first, then neutral events, then ineligible items.
    groups = {
        "positive": [i for i in items if i["direction"] == "positive"],
        "negative": [i for i in items if i["direction"] in ("negative", "mixed")],
        "event": [i for i in items if i["direction"] == "neutral" and i["eligible"]],
        "ineligible": [i for i in items if not i["eligible"]],
    }
    quota = {"positive": 6, "negative": 5, "event": 6, "ineligible": 5}
    chosen, seen = [], set()
    for name, group in groups.items():
        picked = 0
        for item in sorted(group, key=lambda i: (i["symbol"] in seen, -i["weight"])):
            if picked == quota[name]:
                break
            chosen.append(item)
            seen.add(item["symbol"])
            picked += 1
    stats = {
        "items": len(items),
        "eligible": sum(i["eligible"] for i in items),
        "with_link": sum(bool(i.get("url")) for i in items),
        **{k: len(v) for k, v in groups.items()},
        "status": {
            s["symbol"]: (s["breakdown"]["NEWS"]["status"], s["news_score"], s["flags"])
            for s in result["stocks"]
        },
    }
    return chosen[: max(minimum, len(chosen))], stats


# --- 2. thresholds -------------------------------------------------------------------------------


def threshold_groups(settings) -> dict[str, tuple[str, callable]]:
    """name -> (kind, apply(delta) -> settings). Banking is percentile: thresholds unused."""
    metrics = settings.sector_metrics
    small_sets = [n for n in metrics["sets"] if n != "banking"]
    groups = {}

    def fa_apply(selector):
        def apply(delta):
            sm = copy.deepcopy(metrics)
            for set_name, spec in sm["sets"].items():
                for name, rule in spec["metrics"].items():
                    if selector(set_name, name):
                        spec["metrics"][name] = shifted(rule, delta)
            return variant(settings, sector_metrics=sm)

        return apply

    for set_name in small_sets:
        groups[f"FA bộ `{set_name}` (mọi chỉ tiêu)"] = (
            "set",
            fa_apply(lambda s, _n, set_name=set_name: s == set_name),
        )
    names = sorted({m for s in small_sets for m in metrics["sets"][s]["metrics"]})
    for name in names:
        groups[f"FA `{name}`"] = (
            "metric",
            fa_apply(lambda s, n, name=name: n == name and s != "banking"),
        )

    def ta_apply(selected):
        def apply(delta):
            scoring = copy.deepcopy(settings.scoring)
            for name in selected:
                scoring["ta"]["metrics"][name] = shifted(scoring["ta"]["metrics"][name], delta)
            return variant(settings, scoring=scoring)

        return apply

    ta_names = list(settings.scoring["ta"]["metrics"])
    groups["TA mọi chỉ báo"] = ("set", ta_apply(ta_names))
    for name in ta_names:
        groups[f"TA `{name}`"] = ("metric", ta_apply([name]))

    def cycle_apply(delta):
        sm = copy.deepcopy(metrics)
        sm["volatile_margin"]["peak_percentile"] = min(
            100, metrics["volatile_margin"]["peak_percentile"] + 100 * delta
        )
        return variant(settings, sector_metrics=sm)

    groups["Ngưỡng đỉnh chu kỳ (phân vị 80 ± 10/20 điểm)"] = ("cycle", cycle_apply)
    return groups


# --- 3. breakdown ---------------------------------------------------------------------------------


def drivers(stock: dict, weights: dict) -> list[dict]:
    """Every scored indicator with its pull on S vs a neutral 50: (score-50) x w x W."""
    rows = []
    for component in ("FA", "TA"):
        detail = stock["breakdown"][component].get("detail") or {}
        for name, entry in detail.items():
            if name.startswith("_") or not isinstance(entry, dict) or entry.get("score") is None:
                continue
            value = entry.get("value", entry.get("raw"))
            rows.append(
                {
                    "component": component,
                    "metric": name,
                    "value": value,
                    "unit": entry.get("unit"),
                    "mode": entry.get("mode", "absolute"),
                    "absolute": entry.get("absolute_score"),
                    "history": entry.get("own_history_score"),
                    "score": entry["score"],
                    "weight": entry["weight"],
                    "cap": entry.get("margin_cap"),
                    "pull": (entry["score"] - 50) * entry["weight"] * weights[component],
                }
            )
    news = stock["breakdown"]["NEWS"]
    if news.get("score") is not None:
        rows.append(
            {
                "component": "NEWS",
                "metric": "news",
                "value": None,
                "unit": None,
                "mode": news.get("status"),
                "absolute": None,
                "history": None,
                "score": news["score"],
                "weight": 1.0,
                "cap": None,
                "pull": (news["score"] - 50) * weights["NEWS"],
            }
        )
    return sorted(rows, key=lambda r: -r["pull"])


# --- 4. CIR -------------------------------------------------------------------------------------


def cir_alternative(context: dict, settings) -> tuple[dict, dict]:
    from backend.app.analysis.service import _statements, score_inputs
    from scripts.data_availability import bank_crosscheck

    inputs = dict(context["inputs"])
    values = {}
    for symbol, sector in context["sectors"].items():
        if sector != "banking":
            continue
        fundamentals = context["loaded"][symbol][1]
        check = bank_crosscheck(_statements(fundamentals))
        used = inputs[symbol]["cir"]
        values[symbol] = {
            "vci": used.value,
            "computed": check.get("cir_computed"),
            "period": used.period,
        }
        if check.get("cir_computed") is not None:
            inputs[symbol] = {
                **inputs[symbol],
                "cir": dataclasses.replace(used, value=check["cir_computed"]),
            }
    return values, score_inputs({**context, "inputs": inputs}, settings)


# --- 5. P/B --------------------------------------------------------------------------------


def pb_decomposition(context: dict, settings, as_of: date) -> list[dict]:
    from backend.app.analysis.fa import (
        _find_row,
        _latest_quarter,
        _parent_equity,
        _shares_at,
        _value,
        normalize_labels,
    )
    from backend.app.analysis.service import _price_lookup, _statements

    multiplier = float(settings.sector_metrics["method"]["price_unit_multiplier"])
    rows = []
    for symbol in context["sectors"]:
        prices, fundamentals = context["loaded"][symbol][:2]
        st = {k: normalize_labels(v) for k, v in _statements(fundamentals).items()}
        ratio, balance = st["ratio"], st["balance"]
        period = _latest_quarter(balance)
        if period is None or period != _latest_quarter(ratio):
            continue
        pb_row = _find_row(ratio, "P/B")
        vci_pb = _value(pb_row, period) if pb_row is not None else None
        cap_row = _find_row(ratio, "Market Cap")
        vci_cap = _value(cap_row, period) if cap_row is not None else None
        shares, _ = _shares_at(ratio, period)
        parent, _ = _parent_equity(balance, period)
        equity_row = _find_row(balance, "VỐN CHỦ SỞ HỮU")
        total = _value(equity_row, period) if equity_row is not None else None
        price = _price_lookup(prices, multiplier)(as_of)
        if None in (vci_pb, vci_cap, shares, parent, total, price):
            continue
        ours = price * shares / parent
        # Which inputs reproduce VCI's P/B? Price: VCI cap / shares vs our as_of close.
        candidates = {
            "vốn hóa VCI / VCSH mẹ": vci_cap / parent,
            "vốn hóa VCI / tổng VCSH": vci_cap / total,
            "giá as_of × CP / tổng VCSH": price * shares / total,
        }
        best = min(candidates, key=lambda k: abs(candidates[k] / vci_pb - 1))
        rows.append(
            {
                "symbol": symbol,
                "period": period,
                "vci_pb": vci_pb,
                "ours": ours,
                "gap": ours / vci_pb - 1,
                "price": price,
                "vci_price": vci_cap / shares,
                "minority_share": (total - parent) / total,
                "best": best,
                "best_gap": candidates[best] / vci_pb - 1,
                "candidates": candidates,
            }
        )
    return rows


# --- render ---------------------------------------------------------------------------------------


def render(r: dict) -> str:
    base, settings = r["base"], r["settings"]
    weights = settings.scoring["weights"]
    out = [
        f"# Bằng chứng duyệt giai đoạn 2 (as_of {r['as_of']})",
        "",
        f"Snapshot `{r['snapshot']}`; config `{settings.config_hash[:12]}` "
        f"({settings.scoring['version']}, {settings.sector_metrics['version']}, "
        f"{settings.universe.version}); result_hash `{base['result_hash'][:12]}`. Tái tạo: "
        f"`python -m scripts.stage2_review --snapshot data/snapshots/{r['snapshot']} "
        f"--as-of {r['as_of']}`. Số liệu suy ra từ VCI: chỉ dùng nội bộ.",
        "",
    ]
    # 1. news
    sample, stats = r["news"]
    out += [
        "## 1. Ví dụ tin và cách chấm (để duyệt tay)",
        "",
        f"{stats['items']} tin trong cửa sổ của 30 mã; {stats['eligible']} được tính "
        f"({stats['positive']} tích cực, {stats['negative']} tiêu cực/lẫn, "
        f"{stats['event']} sự kiện "
        f"trung tính); {stats['ineligible']} không đủ điều kiện. **Link: {stats['with_link']}/"
        f"{stats['items']}** — VCI không trả link bài (`news_source_link` rỗng 250/250 tin kiểm "
        "tra ngày 12/10/2026); hệ thống không tự ghép URL. Truy vết bằng `record_id` (bảng "
        "`news_items`) + endpoint nguồn `iq.vietcap.com.vn/.../news?ticker=<mã>`.",
        "",
        "Điểm tin = 50 ± 25 mỗi từ khóa giọng điệu ròng (tối đa ±50); trọng số tin = độ mới "
        "(bán rã 14 ngày) × tác động loại sự kiện; tin được tính khi độ tin cậy ≥ 0,50.",
        "",
        "| # | Mã | Ngày | Tiêu đề | Link | Loại sự kiện | Hướng | Điểm tin | Tin cậy | Trọng số "
        "| Tính? | Lý do (từ khóa khớp) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, item in enumerate(sample, 1):
        terms = item.get("matched_terms") or {}
        matched = (
            "; ".join(f"{k}: {', '.join(v)}" for k, v in terms.items() if v) or "không khớp từ khóa"
        )
        link = item["url"] or f"không có (record {item.get('record_id')})"
        out.append(
            f"| {i} | {item['symbol']} | {item['published_at'][:10]} | "
            f"{item['title'].replace('|', '/')} | {link} | {item['event_type']} | "
            f"{item['direction']} | {item['sentiment_score']:g} | {item['confidence']:.2f} | "
            f"{item['weight']:.3f} | {'có' if item['eligible'] else 'không'} | "
            f"{item['reason']}; {matched} |"
        )
    out += ["", "Điểm NEWS theo mã:", "", "| Mã | Trạng thái | Điểm | Cờ |", "|---|---|---|---|"]
    for symbol, (status, score, flags) in sorted(stats["status"].items()):
        news_flags = [f for f in flags if "NEWS" in f]
        out.append(f"| {symbol} | {status} | {_fmt(score)} | {', '.join(news_flags) or '—'} |")

    # 2. thresholds
    out += [
        "",
        "## 2. Độ nhạy theo ngưỡng tuyệt đối",
        "",
        "Mỗi nhóm ngưỡng được **dịch** cả `lower` và `upper` đi δ × (upper − lower), δ ∈ {−20%, "
        "−10%, +10%, +20%} (dịch dải, giữ độ rộng; δ > 0 = khắt khe hơn với chỉ tiêu cao-tốt). "
        "Ngân hàng chấm theo phân vị trong ngành (13 mã) nên ngưỡng tuyệt đối không dùng. So với "
        f"xếp hạng cơ sở ({len(base['main_ranking'])} mã bảng chính).",
        "",
        "| Nhóm ngưỡng | Spearman −20% | −10% | +10% | +20% | Top 5 trùng (min) | Top 10 "
        "trùng (min) | Dịch hạng lớn nhất (mã) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    table = r["thresholds"]
    for name, by_delta in sorted(
        table.items(), key=lambda kv: min(v["spearman"] for v in kv[1].values())
    ):
        worst = max(by_delta.values(), key=lambda v: v["max_shift"])
        out.append(
            f"| {name} | "
            + " | ".join(f"{by_delta[d]['spearman']:.3f}" for d in SHIFTS)
            + f" | {min(v['top5'] for v in by_delta.values())}/5 | "
            f"{min(v['top10'] for v in by_delta.values())}/10 | {worst['max_shift']} "
            f"({worst['mover'] or '—'}) |"
        )
    # 3. rule changes and breakdowns
    out += [
        "",
        "## 3. Thay đổi quy tắc từ scoring-2.0.0 và breakdown",
        "",
        "| Bước | Spearman so với 2.0.0 | Top 5 trùng | Dịch lớn nhất (mã) | Top 5 |",
        "|---|---|---|---|---|",
    ]
    for label, result in r["steps"]:
        c = compare(r["steps"][0][1], result)
        top5 = ", ".join(row["symbol"] for row in result["main_ranking"][:5])
        out.append(
            f"| {label} | {c['spearman']:.3f} | {c['top5']}/5 | "
            f"{c['max_shift']} ({c['mover'] or '—'}) "
            f"| {top5} |"
        )
    old = _ranks(r["steps"][0][1])
    out += ["", "Thứ hạng từng mã qua các bước:", ""]
    out.append("| Mã | " + " | ".join(label for label, _ in r["steps"]) + " |")
    out.append("|---|" + "---|" * len(r["steps"]))
    for symbol in sorted(old, key=old.get):
        out.append(
            f"| {symbol} | "
            + " | ".join(str(_ranks(res).get(symbol, "—")) for _, res in r["steps"])
            + " |"
        )
    stocks = {s["symbol"]: s for s in base["stocks"]}
    for symbol, why in r["breakdown_symbols"]:
        stock = stocks[symbol]
        fa_summary = stock["breakdown"]["FA"].get("detail", {}).get("_summary", {})
        cycle = fa_summary.get("margin_check")
        out += [
            "",
            f"### {symbol} — {why}",
            "",
            f"S = {_fmt(stock['total_score'])} (FA {_fmt(stock['fa_score'])}, TA "
            f"{_fmt(stock['ta_score'])}, NEWS {_fmt(stock['news_score'])}); hạng "
            f"{_ranks(base).get(symbol, '—')}; ngành {stock['sector']} → bộ "
            f"`{fa_summary.get('indicator_set')}`; cờ: {', '.join(stock['flags']) or '—'}.",
        ]
        if cycle:
            signal = cycle["signal"]
            verdict = (
                "ĐỈNH: chặn " + ", ".join(cycle["capped_metrics"]) + " ở 50"
                if cycle["peak"]
                else "không chặn"
            )
            out.append(
                f"Chu kỳ: tín hiệu `{signal['metric']}` = {_fmt(signal.get('value'), 4)}, phân vị "
                f"{_fmt(signal.get('history_percentile'), 0)} trong "
                f"{signal.get('history_quarters')} "
                f"quý (trung vị {_fmt(signal.get('history_median'), 4)}) → "
                f"{verdict}."
            )
        out += [
            "",
            "Kéo S lên/xuống so với mức trung tính 50 = (điểm − 50) × trọng số chỉ tiêu × trọng "
            "số thành phần (điểm S).",
            "",
            "| Thành phần | Chỉ tiêu | Giá trị | Cách chấm | Điểm tuyệt đối | Điểm lịch sử | Điểm "
            "| Trọng số | Kéo S | Chặn chu kỳ |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for row in drivers(stock, weights):
            cap = f"{row['cap']['uncapped_score']:.1f} → 50" if row["cap"] else "—"
            value = _fmt(row["value"], 4) if row["value"] is not None else "—"
            out.append(
                f"| {row['component']} | {row['metric']} | {value} {row['unit'] or ''} | "
                f"{row['mode']} | {_fmt(row['absolute'], 1)} | {_fmt(row['history'], 1)} | "
                f"{row['score']:.1f} | {row['weight']:.2f} | {row['pull']:+.2f} | {cap} |"
            )
    # 4. CIR
    values, alt = r["cir"]
    a, b = _ranks(base), _ranks(alt)
    fa_a = {s["symbol"]: s["fa_score"] for s in base["stocks"]}
    fa_b = {s["symbol"]: s["fa_score"] for s in alt["stocks"]}
    c = compare(base, alt)
    out += [
        "",
        "## 4. CIR ngân hàng: định nghĩa đang dùng và phương án còn lại",
        "",
        "**Đang dùng:** tỷ số `CIR` VCI tính sẵn (TTM, lấy trị tuyệt đối vì VCI ghi âm). "
        "**Phương án còn lại:** |Chi phí quản lý doanh nghiệp| 4 quý / Tổng thu nhập hoạt động 4 "
        "quý từ BCTC (scripts/data_availability.py). CIR chiếm 0,10 trọng số FA ngân hàng, chấm "
        f"phân vị trong 13 ngân hàng. Đổi định nghĩa: Spearman toàn bảng {c['spearman']:.3f}, "
        f"top 5 trùng {c['top5']}/5, dịch lớn nhất {c['max_shift']} ({c['mover'] or '—'}).",
        "",
        "| Mã | Kỳ | CIR VCI | CIR BCTC | Lệch | Điểm CIR (VCI) | Điểm CIR (BCTC) | FA (VCI) | "
        "FA (BCTC) | Hạng (VCI) | Hạng (BCTC) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    detail_a = {s["symbol"]: s["breakdown"]["FA"].get("detail", {}) for s in base["stocks"]}
    detail_b = {s["symbol"]: s["breakdown"]["FA"].get("detail", {}) for s in alt["stocks"]}
    for symbol, v in sorted(values.items()):
        gap = v["computed"] - v["vci"] if None not in (v["computed"], v["vci"]) else None
        out.append(
            f"| {symbol} | {v['period']} | {_fmt(v['vci'] and 100 * v['vci'])}% | "
            f"{_fmt(v['computed'] and 100 * v['computed'])}% | {_fmt(gap and 100 * gap)} đ.% | "
            f"{_fmt(detail_a[symbol].get('cir', {}).get('score'), 1)} | "
            f"{_fmt(detail_b[symbol].get('cir', {}).get('score'), 1)} | {_fmt(fa_a[symbol])} | "
            f"{_fmt(fa_b[symbol])} | {a.get(symbol, '—')} | {b.get(symbol, '—')} |"
        )
    # 5. P/B
    out += [
        "",
        "## 5. P/B hệ thống vs VCI",
        "",
        "Hệ thống: giá đóng cửa phiên cuối ≤ as_of × số CP quý gần nhất / (VCSH − lợi ích CĐ không "
        'kiểm soát). Cột "giá VCI" = vốn hóa VCI / số CP (giá VCI dùng để định giá). '
        '"Khớp nhất" = tổ hợp đầu vào tái tạo đúng P/B VCI.',
        "",
        "| Mã | P/B VCI | P/B hệ thống | Lệch | Giá as_of | Giá VCI | Tỷ trọng CĐ thiểu số "
        "| Khớp nhất | Lệch còn lại |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in sorted(r["pb"], key=lambda x: -abs(x["gap"])):
        out.append(
            f"| {row['symbol']} | {row['vci_pb']:.3f} | {row['ours']:.3f} | "
            f"{100 * row['gap']:+.2f}% "
            f"| {row['price']:,.0f} | {row['vci_price']:,.0f} | {100 * row['minority_share']:.2f}% "
            f"| {row['best']} | {100 * row['best_gap']:+.2f}% |"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.stage2_review")
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 10))
    args = parser.parse_args(argv)
    from scripts.rank import _open_snapshot

    with tempfile.TemporaryDirectory() as tmp:
        _open_snapshot(args.snapshot, Path(tmp))
        os.environ["VN30_DB_PATH"] = str(Path(tmp) / "vn30.sqlite3")
        from backend.app.analysis.service import load_inputs, score_inputs
        from backend.app.core.config import PROJECT_ROOT, load_settings
        from backend.app.data import store

        settings = load_settings()
        selection = [{"symbol": s.symbol, "sector": s.sector} for s in settings.universe.selected]
        context = load_inputs(selection, args.as_of, settings)
        cache_ta()
        base = score_inputs(context, settings)
        old_scoring, old_metrics = stage2_rules(settings)
        stage2 = score_inputs(context, variant(settings, old_scoring, old_metrics))
        atr_only = score_inputs(context, variant(settings, sector_metrics=old_metrics))
        steps = [
            ("2.0.0 (ATR SMA, không chặn chu kỳ)", stage2),
            ("+ ATR Wilder", atr_only),
            ("+ chặn đỉnh chu kỳ (hiện hành)", base),
        ]
        thresholds = {}
        for name, (_, apply) in threshold_groups(settings).items():
            thresholds[name] = {d: compare(base, score_inputs(context, apply(d))) for d in SHIFTS}
        main_rank = base["main_ranking"]
        lowest = main_rank[-1]["symbol"]
        result = {
            "as_of": args.as_of,
            "snapshot": args.snapshot.name,
            "settings": settings,
            "base": base,
            "news": news_sample(base),
            "thresholds": thresholds,
            "steps": steps,
            "breakdown_symbols": [
                ("MSN", "hạng 1 ở bảng giai đoạn 2"),
                ("BSR", "hạng 2 ở bảng giai đoạn 2 (ngành chu kỳ)"),
                ("HPG", "ngành chu kỳ (thép)"),
                (lowest, "thấp nhất bảng chính hiện hành"),
            ],
            "cir": cir_alternative(context, settings),
            "pb": pb_decomposition(context, settings, args.as_of),
        }
        store.engine.dispose()
    text = render(result)
    target = PROJECT_ROOT / "docs" / "STAGE2_REVIEW.md"
    target.write_text(text, encoding="utf-8")
    print(f"-> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
