"""Rank the VN30 selection from a packaged DB snapshot (stage 2, C4-C5).

  python -m scripts.rank --snapshot data/snapshots/vn30-2026-10-09.zip [--as-of 2026-10-10]

The snapshot is unzipped to a temp folder, its sha256 is checked against manifest.json,
and VN30_DB_PATH points the backend at that copy before any backend import, so the real
research DB is never read or written. Writes docs/RANKING_<as_of>.md with the ranking,
status, data_completeness, flags, weight sensitivity and config/data/result hashes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path


def _open_snapshot(path: Path, folder: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        archive.extract("vn30.sqlite3", folder)
        manifest = json.loads(archive.read("manifest.json"))
    digest = hashlib.sha256((folder / "vn30.sqlite3").read_bytes()).hexdigest()
    if digest != manifest["sqlite_sha256"]:
        raise SystemExit(f"Snapshot hỏng: sha256 {digest[:12]} ≠ manifest")
    return manifest


def _fmt(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def render(result: dict, manifest: dict | None, snapshot: str | None) -> str:
    lines = [
        f"# Xếp hạng VN30 ngày {result['as_of_date']}",
        "",
        result["disclaimer"],
        "",
        "Điểm S = 0,45·FA + 0,35·TA + 0,20·NEWS (0–100) là **mức độ đáp ứng tiêu chí**, không "
        "phải xác suất tăng giá. Mức đánh giá theo **phân vị S thực tế** trong bảng chính.",
        "",
        "| Thuộc tính | Giá trị |",
        "|---|---|",
        f"| Dữ liệu | {'snapshot `' + snapshot + '`' if snapshot else 'DB nghiên cứu'} |",
    ]
    if manifest:
        lines += [
            f"| Giá đến ngày | {manifest['data_as_of_price_date']} |",
            f"| BCTC quý mới nhất | {manifest['latest_financial_quarter_end']} |",
            f"| sha256 DB | `{manifest['sqlite_sha256'][:16]}…` |",
        ]
    lines += [
        f"| Biết đến (cutoff) | {result['known_at']} |",
        f"| config_hash | `{result['config_hash'][:16]}…` "
        f"({', '.join(result['config_versions'].values())}) |",
        f"| data_hash | `{result['data_hash'][:16]}…` |",
        f"| result_hash | `{result['result_hash'][:16]}…` |",
        "",
        f"## Bảng chính ({len(result['main_ranking'])} mã đủ FA + TA + NEWS/NO_NEWS)",
        "",
        "| # | Mã | Ngành | S | FA | TA | NEWS | Phân vị | Mức | Đủ dữ liệu | Cờ |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in result["main_ranking"]:
        lines.append(
            f"| {row['rank']} | {row['symbol']} | {row['sector']} | {_fmt(row['total_score'])} "
            f"| {_fmt(row['fa_score'])} | {_fmt(row['ta_score'])} | {_fmt(row['news_score'])} "
            f"| {_fmt(row['percentile'], 0)} | {row['tier']} | {row['data_completeness']:.0f}% "
            f"| {', '.join(row['flags']) or '—'} |"
        )
    lines += [
        "",
        f"## Bảng riêng: chưa đủ điều kiện ({len(result['secondary_ranking'])} mã)",
        "",
        "| Mã | Ngành | Trạng thái | FA | TA | NEWS | Đủ dữ liệu | Lý do |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in result["secondary_ranking"]:
        lines.append(
            f"| {row['symbol']} | {row['sector']} | {row['status']} | {_fmt(row['fa_score'])} "
            f"| {_fmt(row['ta_score'])} | {_fmt(row['news_score'])} | "
            f"{row['data_completeness']:.0f}% | {'; '.join(row['reasons'])[:300]} |"
        )
    sensitivity = result.get("sensitivity") or {}
    if sensitivity.get("sets"):
        lines += [
            "",
            "## Độ nhạy trọng số FA/TA/NEWS",
            "",
            f"Cùng {sensitivity['stocks']} mã của bảng chính, chỉ đổi trọng số; so với "
            f"`{sensitivity['base']}`.",
            "",
            "| Bộ trọng số | FA/TA/NEWS | Spearman | Trùng top 5 | Trùng top 10 "
            "| Dịch hạng lớn nhất |",
            "|---|---|---|---|---|---|",
        ]
        for name, item in sensitivity["sets"].items():
            weights = "/".join(f"{item['weights'][k]:.2f}" for k in ("FA", "TA", "NEWS"))
            lines.append(
                f"| {name} | {weights} | {item['spearman_vs_base']:.3f} | {item['top5_overlap']}/5 "
                f"| {item['top10_overlap']}/10 | {item['max_rank_shift']} |"
            )
        names = list(sensitivity["sets"])
        lines += [
            "",
            "Thứ hạng từng mã theo từng bộ trọng số (ổn định: dịch ≤ 2 hạng; trung bình: ≤ 5; "
            "nhạy: > 5):",
            "",
            "| Mã | " + " | ".join(names) + " | Dịch lớn nhất | Mức ổn định |",
            "|---|" + "---|" * (len(names) + 2),
        ]
        per_stock = sensitivity["per_stock"]
        for symbol in sorted(per_stock, key=lambda s: per_stock[s]["ranks"][sensitivity["base"]]):
            item = per_stock[symbol]
            ranks = " | ".join(str(item["ranks"][n]) for n in names)
            lines.append(f"| {symbol} | {ranks} | {item['max_shift']} | {item['stability']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.rank")
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--as-of", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    manifest = None
    with tempfile.TemporaryDirectory() as tmp:
        if args.snapshot:
            manifest = _open_snapshot(args.snapshot, Path(tmp))
            os.environ["VN30_DB_PATH"] = str(Path(tmp) / "vn30.sqlite3")
        # Backend modules bind their engine at import: import only after VN30_DB_PATH is set.
        from backend.app.analysis.service import analyze_cached
        from backend.app.core.config import PROJECT_ROOT, load_settings
        from backend.app.data import store

        settings = load_settings()
        as_of = args.as_of or (
            date.fromisoformat(manifest["created_at"][:10]) if manifest else date.today()
        )
        selection = [{"symbol": s.symbol, "sector": s.sector} for s in settings.universe.selected]
        result = analyze_cached(selection, as_of, settings)
        store.engine.dispose()  # release the temp DB before the folder is deleted (Windows)
    text = render(result, manifest, args.snapshot.name if args.snapshot else None)
    target = PROJECT_ROOT / "docs" / f"RANKING_{as_of}.md"
    target.write_text(text, encoding="utf-8")
    print(text)
    print(f"-> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
