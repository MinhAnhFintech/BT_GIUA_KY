"""Lớp Transform: hàm thuần (không I/O) làm sạch giá và chuẩn hoá BCTC thành bản ghi financial_ratios.

Quy ước đơn vị khi lưu DB:
- Giá cổ phiếu: nghìn đồng (giữ nguyên theo vnstock, là giá ĐÃ ĐIỀU CHỈNH).
- Số liệu BCTC (revenue, net_income, ...), market_cap: tỷ đồng.
- eps, bvps: đồng / cổ phiếu.
- roe, roa, gross_margin, net_margin, dividend_yield: %.
- pe, pb, ps, ev_ebitda, debt_to_equity, current_ratio, quick_ratio, asset_turnover: lần.

Với số liệu quý, các chỉ số dùng dòng tiền/lợi nhuận được tính theo 4 quý gần nhất (TTM).
"""

import calendar
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

BILLION = 1e9
PAR_VALUE = 10_000  # mệnh giá cổ phiếu VN
META_COLUMNS = {"item", "item_en", "item_id"}
BALANCE_TOLERANCE = 0.005  # 0.5%
ANNUAL_VS_QUARTERS_TOLERANCE = 0.01  # 1%
MAX_PRICE_STALENESS_DAYS = 10

Period = tuple[int, int]  # (year, quarter); quarter = 0 là số liệu năm
StatementSet = dict[str, dict[Period, dict[str, float | None]]]
PriceLookup = Callable[[date], tuple[date, float] | None]


# ===================================================================== Giá


@dataclass
class PriceCleanResult:
    rows: list[dict[str, Any]]
    dropped: int = 0
    warnings: list[str] = field(default_factory=list)


def clean_prices(df: pd.DataFrame | None, start: date, end: date) -> PriceCleanResult:
    """Chuẩn hoá OHLCV: lọc khoảng ngày, bỏ trùng, loại bản ghi thiếu/âm, cảnh báo OHLC lệch."""
    if df is None or df.empty:
        return PriceCleanResult(rows=[])

    data = df.copy()
    # KBS trả time dạng 'YYYY-MM-DD 07:00:00', VCI dạng ngày -> chỉ giữ phần ngày
    data["trade_date"] = pd.to_datetime(data["time"], format="mixed").dt.date
    data = data[(data["trade_date"] >= start) & (data["trade_date"] <= end)]
    data = data.drop_duplicates("trade_date", keep="last").sort_values("trade_date")

    price_cols = ["open", "high", "low", "close"]
    for col in [*price_cols, "volume"]:
        data[col] = pd.to_numeric(data[col], errors="coerce")

    valid = (
        data[price_cols].notna().all(axis=1)
        & (data[price_cols] > 0).all(axis=1)
        & data["volume"].notna()
        & (data["volume"] >= 0)
    )
    dropped = int((~valid).sum())
    data = data[valid]

    warnings: list[str] = []
    if dropped:
        warnings.append(f"Loại {dropped} phiên thiếu dữ liệu hoặc giá không hợp lệ")
    inconsistent = (data["high"] < data[["open", "close", "low"]].max(axis=1) - 1e-9) | (
        data["low"] > data[["open", "close"]].min(axis=1) + 1e-9
    )
    if inconsistent.any():
        sample = ", ".join(str(d) for d in data.loc[inconsistent, "trade_date"].head(5))
        warnings.append(f"{int(inconsistent.sum())} phiên có OHLC không nhất quán (vd: {sample})")

    rows = [
        {
            "trade_date": r.trade_date,
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": int(r.volume),
        }
        for r in data.itertuples(index=False)
    ]
    return PriceCleanResult(rows=rows, dropped=dropped, warnings=warnings)


def detect_price_adjustment(
    fetched: list[dict[str, Any]], stored_closes: dict[date, float], tolerance: float = 0.001
) -> bool:
    """True nếu giá đóng cửa của các ngày chồng lấn khác với DB -> nguồn đã điều chỉnh giá quá khứ."""
    for row in fetched:
        old = stored_closes.get(row["trade_date"])
        if old and abs(row["close"] - old) / old > tolerance:
            return True
    return False


# ===================================================================== BCTC: parse


def parse_period(label: Any) -> Period | None:
    """'2025' -> (2025, 0); '2026-Q2' -> (2026, 2); nhãn khác -> None."""
    m = re.fullmatch(r"(\d{4})(?:-Q([1-4]))?", str(label).strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0)


def period_end(period: Period) -> date:
    year, quarter = period
    month = 12 if quarter == 0 else quarter * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def to_float(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def statement_to_periods(df: pd.DataFrame | None) -> dict[Period, dict[str, float | None]]:
    """Bảng BCTC dạng (item x kỳ) -> {kỳ: {item_id: giá trị}}.

    item_id có thể lặp (vd 'cost' cho nhiều loại tài sản): lần xuất hiện thứ n được đặt key 'id__n'.
    """
    if df is None or df.empty or "item_id" not in df.columns:
        return {}

    keys: list[str] = []
    seen: dict[str, int] = {}
    for item_id in df["item_id"].astype(str):
        seen[item_id] = seen.get(item_id, 0) + 1
        keys.append(item_id if seen[item_id] == 1 else f"{item_id}__{seen[item_id]}")

    result: dict[Period, dict[str, float | None]] = {}
    for idx, col in enumerate(df.columns):
        if col in META_COLUMNS:
            continue
        period = parse_period(col)
        if period is None or period in result:
            continue
        values = df.iloc[:, idx].tolist()
        result[period] = {k: to_float(v) for k, v in zip(keys, values, strict=True)}
    return result


def _pick(items: dict[str, float | None], *candidates: str, prefixes: tuple[str, ...] = ()) -> float | None:
    for key in candidates:
        if items.get(key) is not None:
            return items[key]
    for prefix in prefixes:
        for key, value in items.items():
            if key.startswith(prefix) and value is not None:
                return value
    return None


# ===================================================================== BCTC: chuẩn hoá


@dataclass
class PeriodBase:
    """Số liệu gốc của một kỳ, đơn vị đồng."""

    period: Period
    is_bank: bool
    revenue: float | None
    gross_profit: float | None
    net_income: float | None
    profit_before_tax: float | None
    interest_expense: float | None
    operating_cash_flow: float | None
    depreciation: float | None
    dividends_paid: float | None
    total_assets: float | None
    current_assets: float | None
    current_liabilities: float | None
    inventories: float | None
    cash: float | None
    short_term_debt: float | None
    long_term_debt: float | None
    total_liabilities: float | None
    total_equity: float | None  # gồm cổ đông thiểu số
    equity: float | None  # thuộc cổ đông công ty mẹ
    shares: float | None
    raw: dict[str, dict[str, float | None]]


def extract_base(period: Period, statements: StatementSet) -> PeriodBase:
    inc = statements.get("income_statement", {}).get(period, {})
    bal = statements.get("balance_sheet", {}).get(period, {})
    cfs = statements.get("cash_flow", {}).get(period, {})

    is_bank = "net_interest_income" in inc or "deposits_from_customers" in bal
    total_equity = _pick(bal, "owners_equity")
    minority = _pick(bal, "minority_interests", "minority_interest") or 0.0
    capital = _pick(bal, "paid_in_capital", "charter_capital", "common_shares")
    interest = _pick(inc, "interest_expenses")
    dividends = _pick(cfs, "dividends_paid")

    return PeriodBase(
        period=period,
        is_bank=is_bank,
        revenue=_pick(inc, "net_sales", "total_operating_income"),
        gross_profit=None if is_bank else _pick(inc, "gross_profit"),
        net_income=_pick(inc, "attributable_to_parent_company", "net_profit_loss_after_tax"),
        profit_before_tax=_pick(inc, "net_accounting_profit_loss_before_tax", "profit_before_tax")
        or _pick(cfs, "net_profit_loss_before_tax"),
        interest_expense=abs(interest) if interest is not None else None,
        operating_cash_flow=_pick(
            cfs,
            prefixes=(
                "net_cash_inflows_outflows_from_operating",
                "net_cash_from_operating_activities",
                "net_cash_flows_from_operating_activities",
            ),
        ),
        depreciation=_pick(cfs, "depreciation_and_amortization"),
        dividends_paid=abs(dividends) if dividends is not None else None,
        total_assets=_pick(bal, "total_assets"),
        current_assets=None if is_bank else _pick(bal, "current_assets"),
        current_liabilities=None if is_bank else _pick(bal, "current_liabilities"),
        inventories=_pick(bal, "inventories_net", "inventories"),
        cash=_pick(bal, "cash_and_cash_equivalents"),
        short_term_debt=_pick(bal, "short_term_borrowings"),
        long_term_debt=_pick(bal, "long_term_borrowings"),
        total_liabilities=_pick(bal, "liabilities", "total_liabilities"),
        total_equity=total_equity,
        equity=total_equity - minority if total_equity is not None else None,
        shares=capital / PAR_VALUE if capital else None,
        raw={"income_statement": inc, "balance_sheet": bal, "cash_flow": cfs},
    )


def extract_bases(statements: StatementSet) -> dict[Period, PeriodBase]:
    periods = set().union(*(s.keys() for s in statements.values())) if statements else set()
    return {p: extract_base(p, statements) for p in sorted(periods)}


# ===================================================================== Chỉ số


def _prev_quarter(period: Period, n: int = 1) -> Period:
    year, quarter = period
    index = year * 4 + (quarter - 1) - n
    return index // 4, index % 4 + 1


def _div(a: float | None, b: float | None, scale: float = 1.0) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b * scale


def _positive_div(a: float | None, b: float | None) -> float | None:
    """Bội số định giá chỉ có nghĩa khi mẫu số dương (P/E âm không dùng để so sánh)."""
    if b is None or b <= 0:
        return None
    return _div(a, b)


def _avg(current: float | None, previous: float | None) -> float | None:
    if current is None:
        return None
    return (current + previous) / 2 if previous is not None else current


def _bn(value: float | None) -> float | None:
    return value / BILLION if value is not None else None


def build_financial_records(
    bases: dict[Period, PeriodBase],
    *,
    price_lookup: PriceLookup,
    current_shares: float | None,
    quarter_bases: dict[Period, PeriodBase] | None = None,
) -> list[dict[str, Any]]:
    """Tạo bản ghi financial_ratios cho mọi kỳ trong `bases` (cùng là năm hoặc cùng là quý).

    current_shares: số cổ phiếu lưu hành hiện tại. Vì giá vnstock là giá điều chỉnh,
    vốn hoá tại một kỳ quá khứ = giá điều chỉnh x số cổ phiếu hiện tại.
    quarter_bases: (chỉ dùng cho số liệu năm) để đối chiếu tổng 4 quý với số liệu năm.
    """

    def flow(period: Period, attr: str) -> float | None:
        """Giá trị dòng (doanh thu, lợi nhuận...) cho 12 tháng kết thúc ở `period`."""
        if period[1] == 0:
            return getattr(bases[period], attr)
        total = 0.0
        for i in range(4):
            b = bases.get(_prev_quarter(period, i))
            value = getattr(b, attr) if b else None
            if value is None:
                return None
            total += value
        return total

    def year_ago(period: Period) -> PeriodBase | None:
        return bases.get((period[0] - 1, period[1]))

    records: list[dict[str, Any]] = []
    for period, base in sorted(bases.items()):
        prev = year_ago(period)
        warnings: list[str] = []

        revenue = flow(period, "revenue")
        net_income = flow(period, "net_income")
        gross_profit = flow(period, "gross_profit")
        dividends = flow(period, "dividends_paid")
        pbt = flow(period, "profit_before_tax")
        interest = flow(period, "interest_expense")
        depreciation = flow(period, "depreciation")

        avg_equity = _avg(base.equity, prev.equity if prev else None)
        avg_assets = _avg(base.total_assets, prev.total_assets if prev else None)
        shares = base.shares

        # --- Định giá theo giá đóng cửa gần nhất trước ngày kết thúc kỳ
        valuation: dict[str, Any] | None = None
        market_cap = pe = pb = ps = ev_ebitda = dividend_yield = None
        price_point = price_lookup(period_end(period))
        shares_basis = current_shares or shares
        if price_point and shares_basis:
            price_date, close = price_point
            market_cap = close * 1000 * shares_basis
            pe = _positive_div(market_cap, net_income)
            pb = _positive_div(market_cap, base.equity)
            ps = _positive_div(market_cap, revenue)
            dividend_yield = _div(dividends, market_cap, 100)
            if not base.is_bank and None not in (pbt, interest, depreciation):
                ebitda = pbt + interest + depreciation  # type: ignore[operator]
                debt = (base.short_term_debt or 0) + (base.long_term_debt or 0)
                enterprise_value = market_cap + debt - (base.cash or 0)
                ev_ebitda = _positive_div(enterprise_value, ebitda)
            valuation = {
                "price_date": price_date.isoformat(),
                "adjusted_close": close,
                "shares_basis": shares_basis,
            }

        # --- Kiểm tra chất lượng dữ liệu
        if base.total_assets and base.total_liabilities is not None and base.total_equity is not None:
            gap = abs(base.total_assets - base.total_liabilities - base.total_equity) / base.total_assets
            if gap > BALANCE_TOLERANCE:
                warnings.append(f"Bảng CĐKT không cân: lệch {gap:.2%}")
        if quarter_bases and period[1] == 0:
            for attr in ("revenue", "net_income"):
                annual = getattr(base, attr)
                quarters = [getattr(quarter_bases.get((period[0], q)), attr, None) for q in range(1, 5)]
                if annual and None not in quarters:
                    gap = abs(sum(quarters) - annual) / abs(annual)  # type: ignore[arg-type]
                    if gap > ANNUAL_VS_QUARTERS_TOLERANCE:
                        warnings.append(f"Tổng 4 quý {attr} lệch số liệu năm {gap:.2%}")

        records.append(
            {
                "year": period[0],
                "quarter": period[1],
                # Định giá
                "pe": pe,
                "pb": pb,
                "ps": ps,
                "ev_ebitda": ev_ebitda,
                "eps": _div(net_income, shares),
                "bvps": _div(base.equity, shares),
                "market_cap": _bn(market_cap),
                "dividend_yield": dividend_yield,
                # Hiệu quả
                "roe": _div(net_income, avg_equity, 100) if avg_equity and avg_equity > 0 else None,
                "roa": _div(net_income, avg_assets, 100),
                "gross_margin": _div(gross_profit, revenue, 100),
                "net_margin": _div(net_income, revenue, 100),
                "asset_turnover": None if base.is_bank else _div(revenue, avg_assets),
                # Cơ cấu vốn & thanh khoản
                "debt_to_equity": _div(base.total_liabilities, base.equity),
                "current_ratio": _div(base.current_assets, base.current_liabilities),
                "quick_ratio": _div(
                    (base.current_assets - (base.inventories or 0)) if base.current_assets is not None else None,
                    base.current_liabilities,
                ),
                # Số liệu gốc của riêng kỳ này (quý = 1 quý), tỷ đồng
                "revenue": _bn(base.revenue),
                "gross_profit": _bn(base.gross_profit),
                "net_income": _bn(base.net_income),
                "operating_cash_flow": _bn(base.operating_cash_flow),
                "total_assets": _bn(base.total_assets),
                "current_assets": _bn(base.current_assets),
                "current_liabilities": _bn(base.current_liabilities),
                "long_term_debt": _bn(base.long_term_debt),
                "equity": _bn(base.equity),
                "shares_outstanding": shares,
                "raw_data": {
                    "source": "VCI",
                    "is_bank": base.is_bank,
                    "ratio_basis": "TTM" if period[1] else "annual",
                    "valuation": valuation,
                    "quality_warnings": warnings,
                    "statements": base.raw,
                },
            }
        )
    return records
