"""Data availability report for the static FA indicator sets (stage 2, item A3).

  python -m scripts.data_availability [--as-of 2026-10-10]
  # -> docs/DATA_AVAILABILITY.md (method, coverage; no VCI values: committed)
  # -> docs/DATA_AVAILABILITY_VALUES.md (NIM/CIR/P/E/P/B values: git-ignored)

"Available" is decided by the scoring code itself (compute_fa_inputs): an indicator that is
unavailable here can never enter a score. Also reports own-history depth, plausible
ranges, source vs system-computed formulas, a bank NIM/CIR cross-check against the
statements, P/E and P/B vs VCI, and the stage-1 price checks.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from backend.app.analysis.fa import (
    _find_row,
    _get_period_columns,
    _ttm,
    _value,
    compute_fa_inputs,
    extract_metric_from_financials,
    normalize_labels,
    score_fa_group,
)
from backend.app.analysis.service import _price_lookup, _statements
from backend.app.core.config import PROJECT_ROOT, load_settings, sector_rules
from backend.app.data import store
from backend.app.data.quality import run_checks

OUTPUT = PROJECT_ROOT / "docs" / "DATA_AVAILABILITY.md"  # method + coverage: committed
VALUES = PROJECT_ROOT / "docs" / "DATA_AVAILABILITY_VALUES.md"  # VCI-derived numbers: ignored
EARNING_ASSETS = (
    "Tiền gửi tại Ngân hàng nhà nước Việt Nam",
    "Tiền gửi tại các TCTD khác và cho vay các TCTD khác",
    "Chứng khoán kinh doanh",
    "Chứng khoán đầu tư",
    "Cho vay khách hàng",
)


def bank_crosscheck(statements: dict[str, pd.DataFrame]) -> dict:
    """NIM and CIR recomputed from statements (TTM) for the latest quarter vs VCI's ratio.

    CIR = |operating expenses (Chi phí quản lý doanh nghiệp)| / total operating income, both
    summed over 4 quarters. NIM = 4-quarter net interest income / average of the earning
    assets at the 5 quarter ends t-4..t (deposits at SBV and banks, interbank loans, trading
    and investment securities, net customer loans). VCI does not publish its exact formula,
    so the gap is reported, not corrected.
    """
    income, balance, ratio = (
        normalize_labels(statements[k]) for k in ("income", "balance", "ratio")
    )
    period = (_get_period_columns(income, quarterly_only=True) or [None])[0]
    if period is None:
        return {}
    out = {"period": period}
    opex, revenue = (
        _find_row(income, "Chi phí quản lý doanh nghiệp"),
        _find_row(income, "Tổng thu nhập hoạt động"),
    )
    if opex is not None and revenue is not None:
        a, b = _ttm(opex, period), _ttm(revenue, period)
        out["cir_computed"] = abs(a) / b if a is not None and b else None
    nii = _find_row(income, "Thu nhập lãi thuần")
    rows = [_find_row(balance, label) for label in EARNING_ASSETS]
    year, quarter = int(period[:4]), int(period[-1])
    ends = []
    for _ in range(5):
        ends.append(f"{year}-Q{quarter}")
        quarter -= 1
        if quarter == 0:
            year, quarter = year - 1, 4
    if nii is not None and all(r is not None for r in rows):
        totals = [sum(_value(r, p) or np.nan for r in rows) for p in ends]
        income_ttm = _ttm(nii, period)
        if income_ttm is not None and not any(np.isnan(t) for t in totals):
            out["nim_computed"] = income_ttm / float(np.mean(totals))
    for key, label in (("nim_vci", "NIM"), ("cir_vci", "CIR")):
        row = _find_row(ratio, label)
        value = _value(row, period) if row is not None else None
        out[key] = abs(value) if value is not None else None
    return out


def collect(as_of: date, settings) -> dict:
    vietnam = ZoneInfo("Asia/Ho_Chi_Minh")
    cutoff = datetime.combine(as_of, time.max, vietnam).astimezone(UTC)
    source = settings.sources["provider_source"]
    multiplier = float(settings.sector_metrics["method"]["price_unit_multiplier"])
    rows = {}
    for stock in settings.universe.selected:
        prices = store.get_prices(
            stock.symbol, as_of - timedelta(days=2400), as_of, known_at=cutoff, source=source
        )
        fundamentals = store.get_fundamentals(stock.symbol, known_at=cutoff, source=source)
        statements = _statements(fundamentals)
        price_at = _price_lookup(prices, multiplier)
        inputs = compute_fa_inputs(
            statements,
            stock.sector,
            settings.sector_metrics,
            settings.data_requirements,
            as_of,
            price_at,
        )
        ratio = normalize_labels(statements["ratio"])
        latest = (_get_period_columns(ratio, quarterly_only=True) or [None])[0]
        vci = {}
        for key, label in (("pe", "P/E"), ("pb", "P/B")):
            row = _find_row(ratio, label) if latest else None
            vci[key] = _value(row, latest) if row is not None else None
        ours = {
            key: extract_metric_from_financials(
                statements["income"],
                statements["balance"],
                None,
                ratio,
                key,
                stock.sector,
                None,
                None,
                price_vnd=price_at(as_of),
            )[0]
            for key in ("pe", "pb")
        }
        _, facts = run_checks(store.engine, stock.symbol, "vnstock/" + source.upper(), settings)
        rows[stock.symbol] = {
            "sector": stock.sector,
            "inputs": inputs,
            "quarters": len(_get_period_columns(ratio, quarterly_only=True)),
            "latest": latest,
            "vci": vci,
            "ours": ours,
            "facts": facts,
            "bank": bank_crosscheck(statements) if stock.sector == "banking" else None,
            "first_price": prices.time.min() if not prices.empty else None,
        }
    scored = score_fa_group(
        {s: r["inputs"] for s, r in rows.items()},
        {s: r["sector"] for s, r in rows.items()},
        settings.sector_metrics,
        as_of,
    )
    for symbol, result in scored.items():
        rows[symbol]["fa"] = result
    return rows


def _pct(value):
    return "—" if value is None else f"{value:.2%}"


def _num(value, digits=2):
    return "—" if value is None else f"{value:,.{digits}f}"


def render(rows: dict, as_of: date, settings) -> str:
    metrics = settings.sector_metrics
    method = metrics["method"]
    lines = [
        "# Khả dụng dữ liệu & chỉ tiêu FA",
        "",
        f"Sinh bởi `python -m scripts.data_availability --as-of {as_of}` lúc "
        f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC từ DB nghiên cứu thật (nguồn "
        f"`vnstock/{settings.sources['provider_source']}`), config `{settings.config_hash[:12]}` "
        f"({metrics['version']}).",
        "",
        "Trạng thái **khả dụng** do chính code chấm điểm (`compute_fa_inputs`) quyết định: chỉ "
        "tiêu không khả dụng ở đây không bao giờ vào điểm. Không có chỉ tiêu nào được điền 0.",
        "",
        "## 1. Bộ chỉ tiêu tĩnh theo ngành",
        "",
        f"* Nhóm ≥ {method['percentile_min_peers']} mã có giá trị: điểm = phân vị trong ngành "
        "(chỉ ngân hàng, 13 mã).",
        f"* Nhóm nhỏ hơn: {method['small_group_blend']['absolute']:.0%} ngưỡng tuyệt đối (cắt "
        f"hai đầu = winsorize) + {method['small_group_blend']['own_history']:.0%} phân vị so với "
        f"{method['own_history_min_quarters']}–{method['own_history_max_quarters']} quý trước của "
        "chính công ty; thiếu lịch sử → chỉ tiêu thiếu (không tự chuyển sang chỉ dùng ngưỡng); "
        "cờ `LOW_CONFIDENCE`.",
        "* `vci` = tỷ số VCI tính sẵn (TTM); `tự tính` = hệ thống tính theo công thức. Bội số "
        "định giá luôn tự tính từ giá ngày as_of vì VCI định giá kỳ mới nhất theo giá ngày tải "
        "(30/30 mã: vốn hóa = giá 09/10/2026 × số CP) → dùng số VCI sẽ là look-ahead trong "
        "backtest.",
        "",
    ]
    for set_name, spec in metrics["sets"].items():
        sectors = [s for s, n in metrics["sector_sets"].items() if n == set_name]
        lines += [f"### Bộ `{set_name}` (ngành: {', '.join(sectors)})", "", spec.get("reason", "")]
        for name, reason in spec.get("excluded", {}).items():
            lines.append(f"* **Loại `{name}`**: {reason}")
        lines += [
            "",
            "| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn "
            "| Công thức | Căn cứ ngưỡng |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for name, rule in sector_rules(metrics, sectors[0]).items():
            direction = "cao tốt" if rule.direction == "higher" else "thấp tốt"
            plausible = list(rule.plausible) if rule.plausible else "—"
            origin = "VCI" if rule.source == "vci" else "tự tính"
            lines.append(
                f"| {name} | {rule.weight:.2f} | {direction} "
                f"| {rule.lower:g}–{rule.upper:g} {rule.unit} | {plausible} "
                f"| {origin} | {rule.formula} | {rule.basis} |"
            )
        lines.append("")

    lines += [
        "## 2. Khả dụng theo ngành và độ sâu lịch sử",
        "",
        "Ô do `score_fa_group` quyết định: `✓ pv/k` = chấm phân vị trong k mã cùng ngành; "
        "`✓ n` = khả dụng với n quý lịch sử riêng của công ty; `✗` = thiếu (lý do bên dưới).",
        "",
    ]
    by_set: dict[str, list[str]] = {}
    for symbol, row in rows.items():
        by_set.setdefault(metrics["sector_sets"][row["sector"]], []).append(symbol)
    reasons: dict[str, str] = {}
    for set_name, symbols in by_set.items():
        names = list(sector_rules(metrics, rows[symbols[0]]["sector"]))
        lines += [
            f"### `{set_name}`",
            "",
            "| Mã | Quý BCTC | " + " | ".join(names) + " |",
            "|---|---|" + "---|" * len(names),
        ]
        for symbol in symbols:
            cells = []
            for name in names:
                entry = rows[symbol]["fa"].breakdown[name]
                history = len(rows[symbol]["inputs"][name].history)
                if entry["status"] != "OK":
                    key = f"{symbol}.{name}"
                    reasons[key] = entry.get("reason") or ""
                    cells.append(f"✗ [{key}]")
                elif entry.get("mode") == "sector_percentile":
                    cells.append(f"✓ pv/{entry['peers']}")
                elif entry.get("mode") == "absolute":  # metric already vs own P/E history
                    cells.append("✓ (so lịch sử P/E ≥ 12 quý)")
                else:
                    cells.append(f"✓ {history}")
            lines.append(f"| {symbol} | {rows[symbol]['quarters']} | " + " | ".join(cells) + " |")
        lines.append("")
    if reasons:
        lines += ["Lý do thiếu:", ""] + [f"* `{k}`: {v}" for k, v in sorted(reasons.items())] + [""]

    lines += [
        "## 3–4. Đối chiếu NIM/CIR ngân hàng và định giá với VCI",
        "",
        "Bảng số liệu (giá trị VCI và giá trị tự tính) nằm ở `docs/DATA_AVAILABILITY_VALUES.md`, "
        "không commit vì chưa xác nhận quyền phân phối lại dữ liệu VCI. Tái tạo: "
        f"`python -m scripts.data_availability --as-of {as_of}`.",
        "",
    ]
    public, lines = (
        lines,
        [
            f"# Số liệu đối chiếu với VCI (nội bộ, as_of {as_of})",
            "",
            "## 3. Đối chiếu NIM, CIR ngân hàng: VCI tính sẵn vs tự tính từ BCTC",
            "",
            bank_crosscheck.__doc__.split("\n\n")[1].replace("\n    ", " ").strip(),
            "",
            "| Mã | Kỳ | NIM VCI | NIM tự tính | Lệch | CIR VCI | CIR tự tính | Lệch |",
            "|---|---|---|---|---|---|---|---|",
        ],
    )
    for symbol, row in rows.items():
        bank = row["bank"]
        if not bank:
            continue
        nim_gap = (
            bank["nim_computed"] - bank["nim_vci"]
            if bank.get("nim_computed") is not None and bank.get("nim_vci") is not None
            else None
        )
        cir_gap = (
            bank["cir_computed"] - bank["cir_vci"]
            if bank.get("cir_computed") is not None and bank.get("cir_vci") is not None
            else None
        )
        cells = [
            bank["period"],
            _pct(bank.get("nim_vci")),
            _pct(bank.get("nim_computed")),
            _pct(nim_gap),
            _pct(bank.get("cir_vci")),
            _pct(bank.get("cir_computed")),
            _pct(cir_gap),
        ]
        lines.append(f"| {symbol} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## 4. Định giá: hệ thống tự tính (giá ngày as_of) vs VCI (giá ngày tải)",
        "",
        "P/E = giá × số CP / LNST cổ đông mẹ 4 quý; P/B = giá × số CP / (vốn chủ − lợi ích CĐ "
        "không kiểm soát). Lệch do VCI có thể dùng số CP/vốn khác kỳ hoặc LNST đã điều chỉnh.",
        "",
        "| Mã | Kỳ | P/E VCI | P/E hệ thống | P/B VCI | P/B hệ thống |",
        "|---|---|---|---|---|---|",
    ]
    for symbol, row in rows.items():
        lines.append(
            f"| {symbol} | {row['latest']} | {_num(row['vci']['pe'])} | {_num(row['ours']['pe'])} "
            f"| {_num(row['vci']['pb'])} | {_num(row['ours']['pb'])} |"
        )
    values, lines = lines, public
    lines += [
        "",
        "## 5. Kiểm tra giá (giai đoạn 1, A1–A2)",
        "",
        "* (a) Đơn vị: giá lưu × {1, 1000} phải nằm trong 0,5–2 lần vốn hóa/số CP → bắt lỗi "
        "~1000 lần. (b) Nhất quán: giá đóng cửa đúng phiên VCI định giá vốn hóa (phiên cuối "
        "trước lần tải) phải khớp vốn hóa/số CP trong ±"
        f"{settings.data_requirements['quality']['market_cap_price_tolerance']:.0%} → bắt chuỗi "
        "giá chưa điều chỉnh cổ tức/chia tách hoặc số CP đổi.",
        "* Kết quả 7 mã lệch 0,77–1,37 lần ở giai đoạn 1 (BID, BSR, HPG, LPB, SHB, TCX, VRE): "
        "VCI định giá theo giá 09/10/2026, không theo giá 30/06/2026; tỷ lệ chính là biến động giá "
        "30/06→09/10, đối chiếu KBS khớp (lệch giá đóng cửa ≤ 0,25% trên 75 phiên, cùng mức "
        "biến động, không phiên nào nhảy > 7,5%).",
        "* Phiên thiếu: BSR 8 phiên 07–16/01/2025, MCH 5 phiên 18–24/12/2025. KBS cũng không có "
        "các phiên này; giá/khối lượng quanh khoảng thiếu khớp giữa hai nguồn; phiên ngay sau "
        "có khối lượng tăng vọt → phù hợp tạm ngừng giao dịch khi chuyển sàn UPCoM → HOSE "
        "(cần đối chiếu thông báo HOSE bằng tay). Không điền giá; quy tắc TA: chỉ báo tính "
        "trên phiên thực của mã, khoảng thiếu > 10% cửa sổ → chỉ báo thiếu, có thiếu → cờ "
        "`TA_GAP_IN_WINDOW`.",
        "",
        "| Mã | Đơn vị | Phiên định giá vốn hóa | Lệch | Phiên thiếu | Phiên giá đầu tiên |",
        "|---|---|---|---|---|---|",
    ]
    for symbol, row in rows.items():
        facts = row["facts"]
        lines.append(
            f"| {symbol} | ×{facts.get('price_unit_multiplier') or '?'} | "
            f"{facts.get('market_cap_session', '—')} | {_pct(facts.get('market_cap_price_gap'))} | "
            f"{facts.get('missing_sessions', 0)} | {row['first_price']} |"
        )
    return "\n".join(lines) + "\n", "\n".join(values) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.data_availability")
    parser.add_argument("--as-of", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    settings = load_settings()
    as_of = args.as_of or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    rows = collect(as_of, settings)
    if not any(r["quarters"] for r in rows.values()):
        print("DB chưa có BCTC. Chạy: python -m scripts.refresh --all", file=sys.stderr)
        return 2
    text, values = render(rows, as_of, settings)
    OUTPUT.write_text(text, encoding="utf-8")
    VALUES.write_text(values, encoding="utf-8")
    entries = [
        entry
        for r in rows.values()
        for name, entry in r["fa"].breakdown.items()
        if name != "_summary"
    ]
    available = sum(entry["status"] == "OK" for entry in entries)
    total = len(entries)
    print(f"Đã ghi {OUTPUT.relative_to(PROJECT_ROOT)}: {available}/{total} ô chỉ tiêu khả dụng")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
