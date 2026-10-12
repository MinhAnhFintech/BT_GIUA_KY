"""Phân tích cơ bản: Piotroski F-Score, chỉ số 4 quý gần nhất (TTM), tăng trưởng, dải định giá lịch sử.

Đơn vị đầu vào theo bảng financial_ratios: tỷ đồng, %, lần (xem services/transformers.py).
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from app.models import FinancialRatio, Stock

FINANCIAL_TYPES = {"NH", "CK", "BH"}  # ngân hàng, chứng khoán, bảo hiểm
# Độ trễ công bố BCTC (dùng khi dựng chuỗi định giá để không "nhìn trước" số liệu chưa công bố)
QUARTERLY_PUBLISH_LAG = timedelta(days=30)
ANNUAL_PUBLISH_LAG = timedelta(days=90)
# Phát hành cổ phiếu thu tiền > 1% VCSH đầu kỳ mới coi là pha loãng (bỏ qua ESOP nhỏ)
ISSUANCE_MATERIALITY = 0.01
MIN_VALUATION_POINTS = 120

FA_WEIGHTS = {"piotroski": 0.35, "profitability": 0.25, "growth": 0.20, "valuation": 0.20}


@dataclass
class Criterion:
    key: str
    name: str
    passed: bool | None
    current: float | None = None
    previous: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "passed": self.passed,
            "current": _r(self.current),
            "previous": _r(self.previous),
        }


def _r(value: float | None, digits: int = 2) -> float | None:
    if value is None or (isinstance(value, float) and (np.isnan(value) or np.isinf(value))):
        return None
    return round(float(value), digits)


def _gt(a: float | None, b: float | None) -> bool | None:
    return None if a is None or b is None else a > b


def _period_end(year: int, quarter: int) -> date:
    month = 12 if quarter == 0 else quarter * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def _label(r: FinancialRatio) -> str:
    return f"Q{r.quarter}/{r.year}" if r.quarter else f"Năm {r.year}"


def _band(value: float | None, thresholds: Sequence[tuple[float, int]], default: int = 0) -> int | None:
    """Đổi giá trị thành điểm theo ngưỡng giảm dần: [(20, 100), (15, 75), ...]."""
    if value is None:
        return None
    for threshold, points in thresholds:
        if value >= threshold:
            return points
    return default


class FundamentalService:
    @staticmethod
    def is_financial(stock: Stock, records: Sequence[FinancialRatio]) -> bool:
        if stock.company_type:
            return stock.company_type in FINANCIAL_TYPES
        return bool(records and (records[-1].raw_data or {}).get("is_bank"))

    # ================================================================ Piotroski

    def piotroski(self, annual: Sequence[FinancialRatio], financial: bool) -> dict[str, Any] | None:
        usable = [r for r in annual if r.net_income is not None and r.total_assets]
        if len(usable) < 2:
            return None
        cur, prev = usable[-1], usable[-2]
        if prev.year != cur.year - 1:
            return None

        def leverage(r: FinancialRatio) -> float | None:
            return (r.long_term_debt or 0) / r.total_assets if r.total_assets else None

        issued = self._issued_equity(cur, prev)
        no_dilution = Criterion("no_dilution", "Không phát hành thêm cổ phiếu thu tiền (>1% VCSH)",
                                None if issued is None else issued <= ISSUANCE_MATERIALITY,
                                current=issued * 100 if issued is not None else None)
        roa_pos = Criterion("roa_positive", "ROA dương", _gt(cur.roa, 0), cur.roa)
        roa_up = Criterion("roa_improving", "ROA cải thiện", _gt(cur.roa, prev.roa), cur.roa, prev.roa)

        if financial:
            # F-Score điều chỉnh cho tổ chức tài chính: bỏ các tiêu chí không có ý nghĩa
            # (dòng tiền HĐKD, tài sản ngắn hạn, biên gộp, vòng quay tài sản)
            criteria = [
                roa_pos,
                roa_up,
                Criterion("net_margin_improving", "Biên lợi nhuận ròng cải thiện",
                          _gt(cur.net_margin, prev.net_margin), cur.net_margin, prev.net_margin),
                Criterion("leverage_not_increasing", "Đòn bẩy (Nợ/VCSH) không tăng",
                          None if cur.debt_to_equity is None or prev.debt_to_equity is None
                          else cur.debt_to_equity <= prev.debt_to_equity,
                          cur.debt_to_equity, prev.debt_to_equity),
                no_dilution,
            ]
        else:
            lev_cur, lev_prev = leverage(cur), leverage(prev)
            criteria = [
                roa_pos,
                Criterion("cfo_positive", "Dòng tiền HĐKD dương", _gt(cur.operating_cash_flow, 0),
                          cur.operating_cash_flow),
                roa_up,
                Criterion("accruals", "Dòng tiền HĐKD lớn hơn lợi nhuận (chất lượng lợi nhuận)",
                          _gt(cur.operating_cash_flow, cur.net_income), cur.operating_cash_flow, cur.net_income),
                Criterion("leverage_not_increasing", "Tỷ lệ nợ dài hạn/Tổng tài sản không tăng",
                          None if lev_cur is None or lev_prev is None else lev_cur <= lev_prev,
                          lev_cur * 100 if lev_cur is not None else None,
                          lev_prev * 100 if lev_prev is not None else None),
                Criterion("current_ratio_improving", "Hệ số thanh toán hiện hành cải thiện",
                          _gt(cur.current_ratio, prev.current_ratio), cur.current_ratio, prev.current_ratio),
                no_dilution,
                Criterion("gross_margin_improving", "Biên lợi nhuận gộp cải thiện",
                          _gt(cur.gross_margin, prev.gross_margin), cur.gross_margin, prev.gross_margin),
                Criterion("asset_turnover_improving", "Vòng quay tài sản cải thiện",
                          _gt(cur.asset_turnover, prev.asset_turnover), cur.asset_turnover, prev.asset_turnover),
            ]

        applicable = [c for c in criteria if c.passed is not None]
        score = sum(1 for c in applicable if c.passed)
        normalized = score / len(applicable) * 9 if applicable else None
        return {
            "fiscal_year": cur.year,
            "compared_with": prev.year,
            "variant": "financial" if financial else "standard",
            "score": score,
            "max_score": len(applicable),
            "normalized_9": _r(normalized, 1),
            "rating": None if normalized is None else ("MẠNH" if normalized >= 7 else "TRUNG BÌNH" if normalized >= 4 else "YẾU"),
            "criteria": [c.as_dict() for c in criteria],
        }

    @staticmethod
    def _issued_equity(cur: FinancialRatio, prev: FinancialRatio) -> float | None:
        """Tiền thu từ phát hành cổ phiếu / VCSH đầu kỳ."""
        cash_flow = ((cur.raw_data or {}).get("statements") or {}).get("cash_flow") or {}
        proceeds = cash_flow.get("proceeds_from_issue_of_shares")
        if proceeds is None or not prev.equity or prev.equity <= 0:
            return None
        return max(proceeds, 0) / (prev.equity * 1e9)

    # ================================================================ TTM & tăng trưởng

    @staticmethod
    def _ttm_series(quarterly: Sequence[FinancialRatio], attr: str) -> dict[tuple[int, int], float]:
        by_period = {(r.year, r.quarter): getattr(r, attr) for r in quarterly}
        result = {}
        for (year, quarter) in by_period:
            keys = []
            y, q = year, quarter
            for _ in range(4):
                keys.append((y, q))
                y, q = (y, q - 1) if q > 1 else (y - 1, 4)
            values = [by_period.get(k) for k in keys]
            if None not in values:
                result[(year, quarter)] = float(sum(values))  # type: ignore[arg-type]
        return result

    def ttm_metrics(
        self, annual: Sequence[FinancialRatio], quarterly: Sequence[FinancialRatio]
    ) -> dict[str, Any]:
        rev = self._ttm_series(quarterly, "revenue")
        ni = self._ttm_series(quarterly, "net_income")
        latest_q = next((r for r in reversed(quarterly) if (r.year, r.quarter) in ni), None)

        if latest_q:
            key = (latest_q.year, latest_q.quarter)
            year_ago = (latest_q.year - 1, latest_q.quarter)
            basis, record = f"4 quý đến {_label(latest_q)}", latest_q
            revenue, net_income = rev.get(key), ni[key]
            revenue_prev, net_income_prev = rev.get(year_ago), ni.get(year_ago)
        else:
            usable = [r for r in annual if r.net_income is not None]
            if not usable:
                return {}
            record = usable[-1]
            prev = next((r for r in usable if r.year == record.year - 1), None)
            basis = _label(record)
            revenue, net_income = record.revenue, record.net_income
            revenue_prev = prev.revenue if prev else None
            net_income_prev = prev.net_income if prev else None

        def growth(cur: float | None, old: float | None) -> float | None:
            if cur is None or old is None or old <= 0:
                return None  # tăng trưởng từ nền âm không có ý nghĩa
            return (cur / old - 1) * 100

        return {
            "basis": basis,
            "period": {"year": record.year, "quarter": record.quarter},
            "revenue": _r(revenue, 1),
            "net_income": _r(net_income, 1),
            "revenue_growth_pct": _r(growth(revenue, revenue_prev)),
            "net_income_growth_pct": _r(growth(net_income, net_income_prev)),
            "roe": _r(record.roe),
            "roa": _r(record.roa),
            "gross_margin": _r(record.gross_margin),
            "net_margin": _r(record.net_margin),
            "debt_to_equity": _r(record.debt_to_equity),
            "current_ratio": _r(record.current_ratio),
            "equity": _r(record.equity, 1),
            "dividend_yield": _r(record.dividend_yield),
        }

    # ================================================================ Định giá

    def valuation(
        self,
        prices: pd.DataFrame,
        annual: Sequence[FinancialRatio],
        quarterly: Sequence[FinancialRatio],
        shares: float | None,
        financial: bool,
    ) -> dict[str, Any] | None:
        """Chuỗi P/E, P/B theo ngày = giá điều chỉnh x số CP hiện tại / (LNST 4 quý | VCSH) đã công bố tại ngày đó."""
        if prices.empty or not shares:
            return None

        events: list[dict[str, Any]] = []
        ni_ttm = self._ttm_series(quarterly, "net_income")
        for r in quarterly:
            events.append({
                "publish": _period_end(r.year, r.quarter) + QUARTERLY_PUBLISH_LAG,
                "end": _period_end(r.year, r.quarter),
                "earnings": ni_ttm.get((r.year, r.quarter)),
                "equity": r.equity,
                "period": _label(r),
            })
        for r in annual:
            events.append({
                "publish": _period_end(r.year, 0) + ANNUAL_PUBLISH_LAG,
                "end": _period_end(r.year, 0),
                "earnings": r.net_income,
                "equity": r.equity,
                "period": _label(r),
            })
        events = [e for e in events if e["earnings"] is not None or e["equity"] is not None]
        if not events:
            return None
        ev = pd.DataFrame(events).sort_values(["publish", "end"]).drop_duplicates("publish", keep="last")
        ev["publish"] = pd.to_datetime(ev["publish"])

        px = prices[["date", "close"]].copy()
        px["date"] = pd.to_datetime(px["date"])
        merged = pd.merge_asof(px.sort_values("date"), ev, left_on="date", right_on="publish", direction="backward")
        market_cap_bn = merged["close"] * 1000 * shares / 1e9
        merged["pe"] = np.where(merged["earnings"] > 0, market_cap_bn / merged["earnings"], np.nan)
        merged["pb"] = np.where(merged["equity"] > 0, market_cap_bn / merged["equity"], np.nan)

        last = merged.iloc[-1]
        primary = "pb" if financial else "pe"

        def stats(col: str) -> dict[str, Any]:
            series = merged[col].dropna()
            current = last[col]
            enough = len(series) >= MIN_VALUATION_POINTS and not pd.isna(current)
            return {
                "current": _r(current),
                "median": _r(series.median()) if enough else None,
                "p25": _r(series.quantile(0.25)) if enough else None,
                "p75": _r(series.quantile(0.75)) if enough else None,
                "min": _r(series.min()) if enough else None,
                "max": _r(series.max()) if enough else None,
                "percentile": _r((series < current).mean() * 100, 0) if enough else None,
                "points": int(len(series)),
            }

        pe, pb = stats("pe"), stats("pb")
        main = pb if financial else pe
        current_price = float(last["close"])

        # Vùng giá tham chiếu: bội số hiện tại quay về P25 / trung vị / P75 lịch sử của chính cổ phiếu.
        # Mức P25 là kịch bản thận trọng (thị trường không định giá lại về mức trung bình cũ).
        fair_value = None
        if main["current"] and main["median"]:
            def at(multiple: float) -> float:
                return current_price * multiple / main["current"]

            fair_value = {
                "low": _r(at(main["p25"])),
                "base": _r(at(main["median"])),
                "high": _r(at(main["p75"])),
                "upside_low_pct": _r((at(main["p25"]) / current_price - 1) * 100),
                "upside_base_pct": _r((at(main["median"]) / current_price - 1) * 100),
            }

        weekly = merged.iloc[::5]
        return {
            "method": "P/B" if financial else "P/E",
            "shares_outstanding": int(shares),
            "market_cap": _r(float(market_cap_bn.iloc[-1]), 0),
            "earnings_ttm": _r(last["earnings"], 1),
            "earnings_basis": last["period"],
            "eps_ttm": _r(last["earnings"] * 1e9 / shares, 0) if not pd.isna(last["earnings"]) else None,
            "bvps": _r(last["equity"] * 1e9 / shares, 0) if not pd.isna(last["equity"]) else None,
            "pe": pe,
            "pb": pb,
            "primary_metric": primary,
            "current_price": _r(current_price),
            "fair_value": fair_value,
            "history": [
                {"date": d.date(), "pe": _r(p), "pb": _r(b)}
                for d, p, b in zip(weekly["date"], weekly["pe"], weekly["pb"], strict=True)
            ],
        }

    # ================================================================ Tổng hợp

    def score(self, piotroski: dict | None, ttm: dict, valuation: dict | None) -> dict[str, Any]:
        components: dict[str, int | None] = {
            "piotroski": round(piotroski["normalized_9"] / 9 * 100) if piotroski and piotroski["normalized_9"] is not None else None,
            "profitability": _band(ttm.get("roe"), [(20, 100), (15, 75), (10, 50), (5, 25)]),
            "growth": _band(ttm.get("net_income_growth_pct"), [(20, 100), (10, 75), (0, 50), (-10, 25)]),
            "valuation": None,
        }
        if valuation:
            percentile = valuation[valuation["primary_metric"]]["percentile"]
            if percentile is not None:
                # Bội số càng thấp so với lịch sử càng hấp dẫn
                components["valuation"] = _band(100 - percentile, [(80, 100), (60, 75), (40, 50), (20, 25)])
            elif valuation["primary_metric"] == "pe" and valuation["pe"]["current"] is None:
                components["valuation"] = 0  # đang lỗ -> P/E không xác định

        available = {k: v for k, v in components.items() if v is not None}
        total = (
            sum(v * FA_WEIGHTS[k] for k, v in available.items()) / sum(FA_WEIGHTS[k] for k in available)
            if available else None
        )
        return {"components": components, "weights": FA_WEIGHTS, "score": round(total) if total is not None else None}

    @staticmethod
    def reasons(piotroski: dict | None, ttm: dict, valuation: dict | None) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        if piotroski and piotroski["rating"]:
            out.append({
                "type": {"MẠNH": "bullish", "YẾU": "bearish"}.get(piotroski["rating"], "neutral"),
                "message": f"F-Score {piotroski['score']}/{piotroski['max_score']} (năm {piotroski['fiscal_year']}) - "
                f"sức khoẻ tài chính {piotroski['rating'].lower()}",
            })
        roe = ttm.get("roe")
        if roe is not None:
            out.append({
                "type": "bullish" if roe >= 15 else "bearish" if roe < 8 else "neutral",
                "message": f"ROE {roe:.1f}% ({ttm['basis']})",
            })
        g = ttm.get("net_income_growth_pct")
        if g is not None:
            out.append({
                "type": "bullish" if g >= 10 else "bearish" if g < 0 else "neutral",
                "message": f"LNST {'tăng' if g >= 0 else 'giảm'} {abs(g):.1f}% so với cùng kỳ",
            })
        elif ttm.get("net_income") is not None and ttm["net_income"] <= 0:
            out.append({"type": "bearish", "message": "Doanh nghiệp đang lỗ (4 quý gần nhất)"})
        if valuation:
            m = valuation[valuation["primary_metric"]]
            if m["current"] is not None and m["percentile"] is not None:
                p = m["percentile"]
                position = (
                    "thấp nhất" if p <= 5 else "cao nhất" if p >= 95 else f"ở bách phân vị thứ {p:.0f}"
                )
                out.append({
                    "type": "bullish" if p <= 40 else "bearish" if p >= 70 else "neutral",
                    "message": f"{valuation['method']} {m['current']:.2f} lần - {position} trong lịch sử dữ liệu "
                    f"(dao động {m['min']:.2f}-{m['max']:.2f}, trung vị {m['median']:.2f})",
                })
        return out
