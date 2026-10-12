"""Volatile-margin rule evidence: classification under three measures, 30-stock ranking
before/after the cap, and sensitivity of every convention.

  python -m scripts.margin_review --snapshot data/snapshots/vn30-2026-10-09.zip [--as-of ...]

Writes docs/MARGIN_REVIEW.md (VCI-derived values, git-ignored) and prints it. Inputs are
loaded once; variants only change the `volatile_margin` block of sector_metrics, which
never changes which indicators are valued.
"""

from __future__ import annotations

import argparse
import copy
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

SWEEPS = {
    "cv": (0.15, 0.20, 0.25, 0.30, 0.35, 0.50),
    "std_pp": (0.02, 0.03, 0.04, 0.05, 0.06),
    "mad_pp": (0.02, 0.025, 0.03, 0.04, 0.05),
}
PEAK_PERCENTILES = (60, 70, 80, 90, 100)
FOCUS = ("VIC", "VHM", "VRE", "MSN", "GAS", "GVR")


def _with(settings, **changes):
    from scripts.stage2_review import variant

    metrics = copy.deepcopy(settings.sector_metrics)
    metrics["volatile_margin"].update(changes)
    return variant(settings, sector_metrics=metrics)


def _checks(result) -> dict[str, dict]:
    out = {}
    for stock in result["stocks"]:
        detail = stock["breakdown"]["FA"].get("detail") or {}
        out[stock["symbol"]] = detail.get("_summary", {}).get("margin_check") or {}
    return out


def _capped(result) -> list[str]:
    return sorted(s for s, c in _checks(result).items() if c.get("peak") and c.get("enabled"))


def _ranks(result) -> dict[str, int]:
    return {r["symbol"]: r["rank"] for r in result["main_ranking"]}


def _fmt(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.margin_review")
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
        from scripts.stage2_review import cache_ta, compare

        settings = load_settings()
        selection = [{"symbol": s.symbol, "sector": s.sector} for s in settings.universe.selected]
        context = load_inputs(selection, args.as_of, settings)
        cache_ta()
        rule = settings.sector_metrics["volatile_margin"]
        base = score_inputs(context, settings)
        off = score_inputs(context, _with(settings, enabled=False))
        by_measure = {m: score_inputs(context, _with(settings, measure=m)) for m in SWEEPS}
        old_default = by_measure["cv"]  # sector-metrics-2.3.0 decided on CV alone
        sweeps = {
            (m, t): score_inputs(  # one threshold moves, the decision rule stays
                context, _with(settings, thresholds={**rule["thresholds"], m: t})
            )
            for m, values in SWEEPS.items()
            for t in values
        }
        peaks = {
            p: score_inputs(context, _with(settings, peak_percentile=p)) for p in PEAK_PERCENTILES
        }
        store.engine.dispose()

    measure = rule["measure"]
    th = rule["thresholds"]
    decision = (
        f"bỏ phiếu: biến động khi ≥ {rule['min_votes']}/3 thước đo đạt ngưỡng"
        if measure == "vote"
        else f"`{measure}`"
    )
    lines = [
        f"# Quy tắc biên lợi nhuận biến động (as_of {args.as_of})",
        "",
        f"Snapshot `{args.snapshot.name}`, config `{settings.config_hash[:12]}` "
        f"({settings.sector_metrics['version']}); quy tắc đang dùng {decision}; ngưỡng "
        f"cv {th['cv']}, std {th['std_pp'] * 100:g} điểm %, MAD {th['mad_pp'] * 100:g} điểm %; "
        f"đỉnh = phân vị {rule['peak_percentile']}. {rule['validation']}. Tái tạo: "
        f"`python -m scripts.margin_review --snapshot data/snapshots/{args.snapshot.name}`.",
        "",
        "## 1. Phân loại theo ba thước đo",
        "",
        "| Mã | Ngành | Tín hiệu | CV | Std (đ.%) | MAD (đ.%) | Biến động: CV / Std / MAD "
        "| Phiếu | Quyết định | Phân vị hiện tại | Khác CV một mình? |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    checks = _checks(base)
    cv_checks = _checks(old_default)
    changed = []
    sectors = {s["symbol"]: s["sector"] for s in base["stocks"]}
    for symbol in sorted(checks):
        c = checks[symbol]
        if not c:
            continue
        sig = c["signal"]
        votes = c.get("volatile_by_measure") or {}
        marks = " / ".join({True: "có", False: "không", None: "—"}[votes.get(m)] for m in SWEEPS)
        before = cv_checks.get(symbol) or {}
        flips = (c.get("volatile"), c.get("peak")) != (before.get("volatile"), before.get("peak"))
        if flips:
            changed.append((symbol, before, c))
        std = sig.get("history_std_pp")
        mad = sig.get("history_mad_pp")
        verdict = {True: "biến động", False: "ổn định", None: "—"}[c.get("volatile")]
        lines.append(
            f"| {symbol}{' ★' if symbol in FOCUS else ''} | {sectors[symbol]} | {sig['metric']} | "
            f"{_fmt(sig.get('history_cv'), 3)} | {_fmt(std and 100 * std)} | "
            f"{_fmt(mad and 100 * mad)} | {marks} | {c.get('votes', '—')}/3 | {verdict}"
            f"{' + chặn' if c.get('peak') else ''} | {_fmt(sig.get('history_percentile'), 0)} | "
            f"{'**có**' if flips else 'không'} |"
        )
    lines += [
        "",
        "★ = mã được yêu cầu xem riêng. Mã ngân hàng/CTCK không có biên nên không đánh giá.",
        "",
        "### Mã đổi trạng thái so với CV một mình (mặc định cũ 2.3.0)",
        "",
        "| Mã | CV một mình: biến động / chặn | Quy tắc hiện hành: biến động / chặn | Hạng (CV) "
        "| Hạng (hiện hành) | S (CV) | S (hiện hành) |",
        "|---|---|---|---|---|---|---|",
    ]
    yes = {True: "có", False: "không", None: "—"}
    cv_rank, cur_rank = _ranks(old_default), _ranks(base)
    cv_total = {s["symbol"]: s["total_score"] for s in old_default["stocks"]}
    cur_total = {s["symbol"]: s["total_score"] for s in base["stocks"]}
    for symbol, before, after in changed:
        lines.append(
            f"| {symbol} | {yes[before.get('volatile')]} / {yes[before.get('peak')]} | "
            f"{yes[after.get('volatile')]} / {yes[after.get('peak')]} | "
            f"{cv_rank.get(symbol, '—')} | {cur_rank.get(symbol, '—')} | "
            f"{_fmt(cv_total.get(symbol))} | {_fmt(cur_total.get(symbol))} |"
        )
    if not changed:
        lines.append("| — | | | | | | |")
    c = compare(old_default, base)
    lines += [
        "",
        f"Quy tắc hiện hành so với mặc định cũ (CV một mình), cùng dữ liệu: Spearman "
        f"{c['spearman']:.3f}, top 5 trùng {c['top5']}/5, dịch lớn nhất {c['max_shift']} "
        f"({c['mover'] or '—'}).",
        "",
        "## 2. Xếp hạng 30 mã: trước và sau chặn (quy tắc đang dùng)",
        "",
        "| Mã | Trạng thái | Cờ biên | S trước chặn | S sau chặn | Hạng cũ (tắt) | Hạng mới (bật) "
        "| Dịch |",
        "|---|---|---|---|---|---|---|---|",
    ]
    old, new = _ranks(off), _ranks(base)
    stocks = sorted(
        base["stocks"],
        key=lambda s: (new.get(s["symbol"], 99), s["symbol"]),
    )
    for stock in stocks:
        symbol = stock["symbol"]
        flags = [f for f in stock["flags"] if "MARGIN" in f]
        shift = f"{old[symbol] - new[symbol]:+d}" if symbol in old and symbol in new else "—"
        lines.append(
            f"| {symbol} | {stock['status']} | {', '.join(flags) or '—'} | "
            f"{_fmt(stock.get('total_score_before_margin_cap'))} | {_fmt(stock['total_score'])} | "
            f"{old.get(symbol, '—')} | {new.get(symbol, '—')} | {shift} |"
        )
    c = compare(off, base)
    lines += [
        "",
        f"Bật so với tắt: Spearman {c['spearman']:.3f}, top 5 trùng {c['top5']}/5, dịch lớn "
        f"nhất {c['max_shift']} ({c['mover']}).",
        "",
        "## 3. Quyết định bằng một thước đo duy nhất (ngưỡng mặc định của từng thước đo)",
        "",
        "| Thước đo | Mã bị chặn | Spearman vs đang dùng | Top 5 trùng | Dịch lớn nhất |",
        "|---|---|---|---|---|",
    ]
    for m, result in by_measure.items():
        c = compare(base, result)
        lines.append(
            f"| {m} | {', '.join(_capped(result)) or '—'} | {c['spearman']:.3f} | "
            f"{c['top5']}/5 | {c['max_shift']} ({c['mover'] or '—'}) |"
        )
    lines += [
        "",
        f"## 4. Độ nhạy từng ngưỡng (quy tắc {measure}, phân vị đỉnh 80; đổi một ngưỡng mỗi lần)",
        "",
        "| Thước đo | Ngưỡng | Mã bị chặn | Spearman vs đang dùng | Top 5 trùng |",
        "|---|---|---|---|---|",
    ]
    for (m, t), result in sweeps.items():
        c = compare(base, result)
        shown = t if m == "cv" else f"{t * 100:g} đ.%"
        lines.append(
            f"| {m} | {shown} | {', '.join(_capped(result)) or '—'} | {c['spearman']:.3f} | "
            f"{c['top5']}/5 |"
        )
    lines += [
        "",
        f"## 5. Độ nhạy phân vị đỉnh (quy tắc {measure})",
        "",
        "| Phân vị đỉnh | Mã bị chặn | Spearman | Top 5 trùng |",
        "|---|---|---|---|",
    ]
    for p, result in peaks.items():
        c = compare(base, result)
        lines.append(
            f"| {p} | {', '.join(_capped(result)) or '—'} | {c['spearman']:.3f} | {c['top5']}/5 |"
        )
    target = PROJECT_ROOT / "docs" / "MARGIN_REVIEW.md"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
