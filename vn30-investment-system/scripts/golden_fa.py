"""Golden FA check (stage 2, C2): recompute 5 stocks by hand and compare with the system.

  python -m scripts.golden_fa [--as-of 2026-10-10]   # -> docs/GOLDEN_FA.md; exit 1 on mismatch

Independent of the scoring code: raw rows are read with plain SQL (newest vintage known at
the 16:00-safe cutoff of as_of), every formula is re-implemented below in plain Python from
the definitions in config/sector_metrics.yaml, and only the final comparison calls the
system (analyze_cached). One stock per sector group: VCB (banking, sector percentile),
SSI (securities), MWG (retail), HPG (steel), FPT (technology/consumer; the last four
use absolute + own-history blend).
"""

from __future__ import annotations

import argparse
import calendar
import sqlite3
import statistics
import sys
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from backend.app.core.config import PROJECT_ROOT, load_settings
from backend.app.data import store

OUTPUT = PROJECT_ROOT / "docs" / "GOLDEN_FA.md"
GOLDEN = {
    "VCB": "banking",
    "SSI": "securities",
    "MWG": "retail",
    "HPG": "steel",
    "FPT": "technology",
}
BANKS = ("ACB", "BID", "CTG", "HDB", "LPB", "MBB", "SHB", "SSB", "STB", "TCB", "VCB", "VIB", "VPB")
TOLERANCE = 1e-6


def end_of(label: str) -> date:
    year, quarter = int(label[:4]), int(label[-1])
    month = quarter * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def back(label: str, quarters: int) -> str:
    index = int(label[:4]) * 4 + int(label[-1]) - 1 - quarters
    return f"{index // 4}-Q{index % 4 + 1}"


class Raw:
    """Newest known value per (metric, quarter) and closes, straight from SQLite."""

    def __init__(self, db: sqlite3.Connection, symbol: str, cutoff: str, as_of: date):
        rows = db.execute(
            """select metric, period_end, value, fetched_at from fundamental_values
               where symbol=? and source='vnstock/VCI' and period_type='quarter'
                 and available_at <= ? order by fetched_at""",
            (symbol, cutoff),
        ).fetchall()
        self.values: dict[tuple[str, str], float | None] = {}
        for metric, end, value, _ in rows:  # later fetch overwrites earlier
            day = date.fromisoformat(end)
            label = f"{day.year}-Q{(day.month - 1) // 3 + 1}"
            self.values[(metric, label)] = float(value) if value is not None else None
        bars = db.execute(
            """select as_of_date, close, fetched_at from price_bars
               where symbol=? and source='vnstock/VCI' and available_at <= ? and as_of_date <= ?
               order by fetched_at""",
            (symbol, cutoff, as_of.isoformat()),
        ).fetchall()
        closes = {}
        for day, close, _ in bars:
            closes[date.fromisoformat(day)] = float(close) * 1000  # thousand VND -> VND
        self.closes = sorted(closes.items())
        self.quarters = sorted(
            {label for (metric, label) in self.values if metric.startswith("ratio:")}, reverse=True
        )

    def v(self, metric: str, label: str) -> float | None:
        return self.values.get((metric, label))

    def ttm(self, metric: str, label: str) -> float | None:
        parts = [self.v(metric, back(label, k)) for k in range(4)]
        return sum(parts) if all(p is not None for p in parts) else None

    def price(self, day: date) -> float | None:
        known = [c for d, c in self.closes if d <= day]
        return known[-1] if known else None


def yoy(raw, metric, p):
    now, before = raw.v(metric, p), raw.v(metric, back(p, 4))
    return None if now is None or before in (None, 0) else (now - before) / abs(before)


def ratio(raw, metric, p, absolute=False):
    value = raw.v(metric, p)
    if value in (None, 0):
        return None
    return abs(value) if absolute else value


def market_cap(raw, p, price):
    shares = raw.v("ratio:Outstanding Shares (mil)", p)
    return None if price is None or not shares else price * shares


def parent_equity(raw, p, minority_labels):
    equity = raw.v("balance:Vốn chủ sở hữu", p)
    if equity is None:
        equity = raw.v("balance:VỐN CHỦ SỞ HỮU", p)
    minority = next((raw.v(m, p) for m in minority_labels if raw.v(m, p) is not None), None)
    return None if equity is None or minority is None else equity - minority


def pb(raw, p, price, minority_labels):
    cap, equity = market_cap(raw, p, price), parent_equity(raw, p, minority_labels)
    return None if cap is None or not equity or equity <= 0 else cap / equity


def pe(raw, p, price, parent_label):
    cap, profit = market_cap(raw, p, price), raw.ttm(parent_label, p)
    return None if cap is None or profit is None or profit <= 0 else cap / profit


CORP_MINORITY = ("balance:Lợi ích cổ đông không kiểm soát", "balance:Lợi ích của cổ đông thiểu số")
BANK_MINORITY = ("balance:Lợi ích của cổ đông thiểu số",)
NPAT = "income:Lãi/(lỗ) thuần sau thuế"
REVENUE = "income:Doanh thu thuần"
COGS = "income:Giá vốn hàng bán"
PARENT = "income:Lợi nhuận của Cổ đông của Công ty mẹ"
GROSS_LOANS = "balance:Cho vay khách hàng [Loans and advances to customers]"


def formulas(raw: Raw, p: str, price: float | None) -> dict[str, tuple]:
    """Indicator -> (value, text showing the hand calculation) at quarter p."""

    def margin(top, bottom):
        a, b = raw.v(top, p), raw.v(bottom, p)
        return None if a is None or b is None or b <= 0 else a / b

    gross = margin(COGS, REVENUE)
    debt = [raw.v("balance:Vay ngắn hạn", p), raw.v("balance:Vay dài hạn", p)]
    cash, ebitda = raw.v("balance:Tiền và tương đương tiền", p), raw.v("ratio:EBITDA", p)
    net_debt = sum(debt) - cash if None not in debt and cash is not None else None
    cap = market_cap(raw, p, price)
    inv_now, inv_old = raw.v("balance:Hàng tồn kho", p), raw.v("balance:Hàng tồn kho", back(p, 4))
    cogs_ttm = raw.ttm(COGS, p)
    gain = raw.v("income:Lãi từ các tài sản tài chính ghi nhận thông qua lãi/lỗ ( FVTPL)", p)
    loss = raw.v("income:Lỗ các tài sản tài chính ghi nhận thông qua lãi lỗ (FVTPL)", p)
    gain0 = raw.v(
        "income:Lãi từ các tài sản tài chính ghi nhận thông qua lãi/lỗ ( FVTPL)", back(p, 4)
    )
    loss0 = raw.v("income:Lỗ các tài sản tài chính ghi nhận thông qua lãi lỗ (FVTPL)", back(p, 4))
    fvtpl = (
        ((gain + loss) - (gain0 + loss0)) / abs(gain0 + loss0)
        if None not in (gain, loss, gain0, loss0) and gain0 + loss0 != 0
        else None
    )
    equity = raw.v("balance:Vốn chủ sở hữu", p)
    loans = raw.v("balance:Các khoản cho vay", p)
    opex_ttm = raw.ttm("income:Chi phí quản lý doanh nghiệp", p)
    income_ttm = raw.ttm("income:Tổng thu nhập hoạt động", p)
    return {
        "roe": (ratio(raw, "ratio:ROE (%)", p), "VCI ROE (%)"),
        "roa": (ratio(raw, "ratio:ROA (%)", p), "VCI ROA (%)"),
        "nim": (ratio(raw, "ratio:Net Interest Margin", p), "VCI NIM"),
        "npl": (ratio(raw, "ratio:NPL (%)", p), "VCI NPL"),
        "npl_coverage": (
            ratio(raw, "ratio:Loan Loss Reserves/NPLs", p, absolute=True),
            "|VCI LLR/NPL|",
        ),
        "casa": (ratio(raw, "ratio:CASA Ratio", p), "VCI CASA"),
        "cir": (
            abs(opex_ttm) / income_ttm
            if None not in (opex_ttm, income_ttm) and income_ttm > 0
            else None,
            f"|CP hoạt động 4Q {opex_ttm}| / TN hoạt động 4Q {income_ttm}",
        ),
        "loan_growth": (
            yoy(raw, GROSS_LOANS, p)
            if raw.v(GROSS_LOANS, p) is not None
            else yoy(raw, "balance:Cho vay khách hàng", p),
            "dư nợ cho vay KH (gộp) quý t / cùng quý năm trước - 1",
        ),
        "pb": (
            pb(
                raw,
                p,
                price,
                BANK_MINORITY if raw.v(CORP_MINORITY[0], p) is None else CORP_MINORITY,
            ),
            f"giá {price} x CP / (VCSH - CĐKKS)",
        ),
        "pe": (pe(raw, p, price, PARENT), f"giá {price} x CP / LNST mẹ 4Q {raw.ttm(PARENT, p)}"),
        "revenue_yoy": (
            yoy(raw, REVENUE, p),
            f"DT {raw.v(REVENUE, p)} / {raw.v(REVENUE, back(p, 4))} - 1",
        ),
        "profit_yoy": (yoy(raw, NPAT, p), f"LNST {raw.v(NPAT, p)} vs {raw.v(NPAT, back(p, 4))}"),
        "eps_yoy": (
            yoy(raw, "income:Lãi cơ bản trên cổ phiếu (VND)", p),
            f"EPS {raw.v('income:Lãi cơ bản trên cổ phiếu (VND)', p)} vs "
            f"{raw.v('income:Lãi cơ bản trên cổ phiếu (VND)', back(p, 4))}",
        ),
        "net_margin": (margin(NPAT, REVENUE), f"LNST {raw.v(NPAT, p)} / DT {raw.v(REVENUE, p)}"),
        "gross_margin": (
            None if gross is None else 1 - abs(gross),
            f"1 - |GV {raw.v(COGS, p)}| / DT {raw.v(REVENUE, p)}",
        ),
        "inventory_turnover": (
            abs(cogs_ttm) / ((inv_now + inv_old) / 2)
            if None not in (cogs_ttm, inv_now, inv_old) and inv_now + inv_old > 0
            else None,
            f"|GV 4Q {cogs_ttm}| / TB(HTK {inv_now}, {inv_old})",
        ),
        "cash_cycle": (raw.v("ratio:Cash Cycle", p), "VCI Cash Cycle"),
        "inventory_days": (ratio(raw, "ratio:Days Inventory Outstanding", p), "VCI DIO"),
        "net_debt_ebitda": (
            net_debt / ebitda if net_debt is not None and ebitda and ebitda > 0 else None,
            f"(vay {debt} - tiền {cash}) / EBITDA {ebitda}",
        ),
        "ev_ebitda": (
            (cap + net_debt) / ebitda
            if cap is not None and net_debt is not None and ebitda and ebitda > 0
            else None,
            f"(vốn hóa {cap} + nợ ròng {net_debt}) / EBITDA {ebitda}",
        ),
        "brokerage_revenue_yoy": (
            yoy(raw, "income:Doanh thu nghiệp vụ môi giới chứng khoán", p),
            "DT môi giới YoY",
        ),
        "margin_equity": (
            loans / equity if loans is not None and equity and equity > 0 else None,
            f"cho vay {loans} / VCSH {equity}",
        ),
        "fvtpl_profit_yoy": (fvtpl, f"(lãi {gain} + lỗ {loss}) vs ({gain0} + {loss0})"),
    }


def clip_score(value, rule):
    clipped = max(rule["lower"], min(value, rule["upper"]))
    share = (clipped - rule["lower"]) / (rule["upper"] - rule["lower"])
    return 100 * (share if rule["direction"] == "higher" else 1 - share)


def beat_share(value, others, direction):
    worse = sum(1 for o in others if (o < value if direction == "higher" else o > value))
    ties = sum(1 for o in others if o == value)
    return (worse + 0.5 * ties) / len(others)


def golden(as_of: date) -> dict:
    settings = load_settings()
    metrics = settings.sector_metrics
    cutoff = (
        datetime.combine(as_of, time.max, ZoneInfo("Asia/Ho_Chi_Minh"))
        .astimezone(UTC)
        .replace(tzinfo=None)
        .isoformat(sep=" ")
    )
    db = sqlite3.connect(store.engine.url.database)
    raws = {s: Raw(db, s, cutoff, as_of) for s in {*GOLDEN, *BANKS}}
    out = {}
    for symbol, sector in GOLDEN.items():
        raw = raws[symbol]
        set_name = metrics["sector_sets"][sector]
        rules = metrics["sets"][set_name]["metrics"]
        latest = raw.quarters[0]
        price = raw.price(as_of)
        now = formulas(raw, latest, price)
        rows, total = [], 0.0

        def history_of(name, raw=raw, latest=latest, rules=rules):
            values = []
            for q in [q for q in raw.quarters if q < latest][:20]:
                old = formulas(raw, q, raw.price(end_of(q)))[name][0]
                low, high = rules[name]["plausible"]
                if old is not None and low <= old <= high:
                    values.append(old)
            return values

        # Volatile-margin rule: dispersion of the margin over previous quarters (measure in
        # config) >= threshold and margin at/above P80 of that history caps metrics at 50.
        cycle = metrics.get("volatile_margin") or {}
        peak, cycle_note = False, ""
        signal = next((m for m in cycle.get("signal", []) if m in rules), None)
        if signal and cycle["enabled"]:
            margins = history_of(signal)
            if now[signal][0] is not None and len(margins) >= 12:
                mean, middle = statistics.fmean(margins), statistics.median(margins)
                measures = {
                    "cv": statistics.pstdev(margins) / mean if mean > 0 else None,
                    "std_pp": statistics.pstdev(margins),
                    "mad_pp": 1.4826 * statistics.median(abs(m - middle) for m in margins),
                }
                says = {
                    m: mean <= 0 if v is None else v >= cycle["thresholds"][m]
                    for m, v in measures.items()
                }
                measure = cycle["measure"]
                if measure == "vote":
                    volatile = sum(says.values()) >= cycle["min_votes"]
                else:
                    volatile = says[measure]
                pct = 100 * beat_share(now[signal][0], margins, "higher")
                peak = volatile and pct >= cycle["peak_percentile"]
                cycle_note = (
                    f"{signal} {now[signal][0]:.6g}, {measure} {sum(says.values())}/3, "
                    f"phân vị {pct:.2f} của {len(margins)} quý"
                )
        for name, rule in rules.items():
            value, text = now.get(name, (None, ""))
            if name == "pe_relative_history":
                current = now["pe"][0]
                hist = [
                    pe(raw, q, raw.price(end_of(q)), PARENT)
                    for q in sorted({k[1] for k in raw.values if k[0] == PARENT}, reverse=True)[
                        1:21
                    ]
                ]
                hist = [h for h in hist if h is not None]
                value = current / statistics.median(hist) if current and len(hist) >= 12 else None
                middle = statistics.median(hist) if hist else None
                text = f"P/E {current} / trung vị {len(hist)} quý {middle}"
                score = clip_score(value, rule)
                detail = f"tuyệt đối {score:.4f}"
            elif sector == "banking":
                peers = [
                    formulas(raws[b], raws[b].quarters[0], raws[b].price(as_of))[name][0]
                    for b in BANKS
                ]
                peers = [x for x in peers if x is not None]
                others = list(peers)
                others.remove(value)
                score = 100 * beat_share(value, others, rule["direction"])
                detail = f"phân vị trong {len(peers)} ngân hàng"
            else:
                history = history_of(name)
                absolute = clip_score(value, rule)
                own = 100 * beat_share(value, history, rule["direction"])
                score = 0.5 * absolute + 0.5 * own
                detail = f"0,5 x {absolute:.4f} + 0,5 x {own:.4f} ({len(history)} quý)"
            if peak and name in cycle["capped_metrics"] and score > cycle["cap_score"]:
                detail += f" = {score:.4f} → chặn đỉnh biên {cycle['cap_score']} ({cycle_note})"
                score = float(cycle["cap_score"])
            total += rule["weight"] * score
            rows.append((name, value, text, round(score, 4), rule["weight"], detail))
        out[symbol] = {
            "sector": sector,
            "period": latest,
            "price": price,
            "rows": rows,
            "fa": round(total, 4),
        }
    return out


def main(argv: list[str]) -> int:
    from backend.app.analysis.service import analyze_cached

    parser = argparse.ArgumentParser(prog="python -m scripts.golden_fa")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 10))
    as_of = parser.parse_args(argv).as_of
    settings = load_settings()
    expected = golden(as_of)
    selection = [{"symbol": s.symbol, "sector": s.sector} for s in settings.universe.selected]
    system = {s["symbol"]: s for s in analyze_cached(selection, as_of, settings)["stocks"]}
    lines = [
        "# Golden test FA: tính tay vs hệ thống",
        "",
        f"`python -m scripts.golden_fa --as-of {as_of}` — config `{settings.config_hash[:12]}`. "
        "Cột *tính tay* đọc SQL thô và tính lại công thức độc lập (scripts/golden_fa.py); cột "
        f"*hệ thống* là `analyze_cached`. Sai lệch cho phép {TOLERANCE:g}.",
        "",
    ]
    mismatches = 0
    for symbol, case in expected.items():
        fa = system[symbol]["breakdown"]["FA"]
        lines += [
            f"## {symbol} ({case['sector']}, kỳ {case['period']}, "
            f"giá as_of {case['price']:,.0f} VND)",
            "",
            "| Chỉ tiêu | Phép tính tay | Giá trị tay | Giá trị HT | Điểm tay | Điểm HT "
            "| Cách chấm | Trọng số |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for name, value, text, score, weight, detail in case["rows"]:
            entry = fa["detail"][name]
            ok = (
                entry.get("value") is not None
                and abs(entry["value"] - value) <= TOLERANCE * max(1, abs(value))
                and abs(entry["score"] - score) <= 1e-3
            )
            mismatches += not ok
            lines.append(
                f"| {name} | {text} | {value:.6g} | {entry.get('value'):.6g} | {score:.4f} | "
                f"{entry.get('score')} | {detail} | {weight} |" + ("" if ok else " **LỆCH**")
            )
        same = fa["score"] is not None and abs(fa["score"] - case["fa"]) <= 1e-3
        mismatches += not same
        lines += [
            "",
            f"**FA tay = Σ trọng số × điểm = {case['fa']:.4f}; FA hệ thống = {fa['score']}** "
            + ("✓ khớp" if same else "**LỆCH**"),
            "",
        ]
    lines.append(f"Kết quả: {'KHỚP TOÀN BỘ' if not mismatches else f'{mismatches} chỗ lệch'}.")
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
