"""Fundamental Analysis scoring engine with sector-specific metrics."""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FAResult:
    """FA score with full breakdown for transparency."""

    score: float | None
    status: str  # COMPLETE, PARTIAL_ANALYSIS, INSUFFICIENT_DATA
    reasons: list[str]
    breakdown: dict[str, Any]


def extract_metric_from_financials(
    income: pd.DataFrame | None,
    balance: pd.DataFrame | None,
    cashflow: pd.DataFrame | None,
    ratio: pd.DataFrame | None,
    metric_name: str,
    sector: str,
    requirements: dict[str, Any] | None = None,
    as_of: date | None = None,
    price_vnd: float | None = None,
    price_at=None,
) -> tuple[float | None, str | None]:
    """Extract a specific FA metric value from financial statements.

    ``as_of`` enables the freshness guard: ratios whose newest period is older than
    ``fundamental_stale_days + quarter_publication_lag_days`` are rejected instead of
    silently scoring a stale (e.g. 2018) value.

    Valuation multiples use ``price_vnd`` (close on/before as_of, VND), never VCI's
    precomputed P/E or P/B, which are valued at the fetch-day price. ``price_at(date)``
    gives the close (VND) on/before a past date for P/E-history comparisons.

    Returns:
        Tuple of (value, reason_if_missing).
    """
    max_age = _max_ratio_age(requirements)
    valuation = {
        "pb": lambda: _compute_pb(ratio, balance, price_vnd),
        "pe": lambda: _compute_pe(ratio, income, price_vnd),
        "ev_ebitda": lambda: _compute_ev_ebitda(ratio, balance, price_vnd),
        "pe_relative_history": lambda: _compute_pe_relative_history(
            ratio, income, price_vnd, price_at, requirements
        ),
    }
    if metric_name in valuation:
        stale = _latest_stale(ratio, as_of, max_age)
        if stale is not None:
            return None, stale
        try:
            return valuation[metric_name]()
        except Exception as e:
            logger.warning("Failed to value %s for %s: %s", metric_name, sector, type(e).__name__)
            return None, "METRIC_EXTRACTION_FAILED"
    try:
        if metric_name == "revenue_yoy":
            return _compute_yoy(income, "Doanh thu thuần", "revenue")
        elif metric_name == "profit_yoy":
            return _compute_yoy(income, "Lợi nhuận sau thuế", "profit")
        elif metric_name == "roe":
            return _extract_ratio(ratio, "ROE", as_of, max_age)
        elif metric_name == "roa":
            return _extract_ratio(ratio, "ROA", as_of, max_age)
        elif metric_name == "net_margin":
            return _compute_margin(income)
        elif metric_name == "gross_margin":
            return _compute_gross_margin(income)
        elif metric_name == "pe_relative_median":
            return _compute_pe_relative(
                ratio, (requirements or {}).get("valuation_history_quarters", 12), as_of, max_age
            )
        elif metric_name == "inventory_turnover":
            return _compute_inventory_turnover(income, balance)
        elif metric_name == "cfo_profit":
            return _compute_cfo_profit(cashflow, income)
        elif metric_name == "cfo_capex":
            return _compute_cfo_capex(cashflow)
        elif metric_name == "debt_ebitda":
            return _compute_debt_ebitda(balance, income, ratio)
        # Banking specific
        elif metric_name == "nim":
            return _extract_ratio(ratio, "NIM", as_of, max_age)
        elif metric_name == "npl":
            return _extract_ratio(ratio, "NPL", as_of, max_age)
        elif metric_name == "npl_coverage":
            # VCI stores loan-loss reserves as negatives: -2.79 means 279% coverage.
            return _extract_ratio(ratio, "NPL Coverage", as_of, max_age, absolute=True)
        elif metric_name == "cir":
            # Computed from statements (stage 3 review B): VCI's precomputed CIR differs from
            # |operating expenses| / total operating income by up to ~7pp (STB, SHB).
            return _compute_cir(income)
        elif metric_name == "casa":
            return _extract_ratio(ratio, "CASA", as_of, max_age)
        elif metric_name == "loan_growth":
            # VCI "Loans Growth (%)" is quarter-on-quarter (VCB 2026-Q2: 0.18% = QoQ,
            # YoY 13.0%), so credit growth is computed YoY from the balance sheet.
            label = (
                "Cho vay KH gộp"
                if _find_row(balance, "Cho vay KH gộp") is not None
                else "Cho vay KH"
            )
            return _compute_yoy(balance, label, "customer_loans")
        elif metric_name == "inventory_days":
            return _extract_ratio(ratio, "DIO", as_of, max_age)
        elif metric_name == "cash_cycle":
            return _extract_ratio(ratio, "Cash Cycle", as_of, max_age, allow_zero=True)
        elif metric_name == "eps_yoy":
            return _compute_yoy(income, "EPS", "eps")
        elif metric_name == "net_debt_ebitda":
            return _compute_net_debt_ebitda(balance, ratio)
        # Securities specific
        elif metric_name == "brokerage_revenue_yoy":
            return _compute_yoy(income, "Doanh thu môi giới", "brokerage_revenue")
        elif metric_name == "leverage":
            return _compute_leverage(balance)
        elif metric_name == "margin_equity":
            return _compute_margin_equity(balance)
        elif metric_name == "fvtpl_profit_yoy":
            return _compute_net_fvtpl_yoy(income)
        else:
            return None, f"Unknown metric: {metric_name}"
    except Exception as e:
        logger.warning("Failed to extract %s for %s: %s", metric_name, sector, type(e).__name__)
        return None, "METRIC_EXTRACTION_FAILED"


# Explicit aliases avoid selecting subtotal and adjustment rows by substring.
LABELS = {
    "Doanh thu thuần": (
        "Doanh thu thuần về bán hàng và cung cấp dịch vụ",
        "Net Sales",
        "Net Revenue",
        "Revenue (Bn. VND)",
    ),
    "Lợi nhuận sau thuế": (
        "Lợi nhuận sau thuế thu nhập doanh nghiệp",
        "Lãi/(lỗ) thuần sau thuế",
        "Net Profit For the Year",
        "Net Profit For the Year (Bn. VND)",
    ),
    "Giá vốn": ("Giá vốn hàng bán", "Cost of Sales", "Cost of Goods Sold"),
    "Hàng tồn kho": ("Inventories", "Inventory"),
    "CFO": (
        "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
        "Lưu chuyển tiền tệ ròng từ các hoạt động sản xuất kinh doanh",
        "Net cash flows from operating activities",
        "Net Cash From Operating Activities",
        "Operating Cash Flow",
    ),
    "CAPEX": (
        "Tiền chi để mua sắm, xây dựng TSCĐ và các tài sản dài hạn khác",
        "Purchase of Fixed Assets",
        "Capital Expenditure",
        "CAPEX",
    ),
    "Nợ vay": ("Interest-bearing Debt", "Total Borrowings", "Total Debt"),
    "Nợ vay ngắn hạn": (
        "Vay và nợ thuê tài chính ngắn hạn",
        "Vay ngắn hạn",
        "Short-term Borrowings",
    ),
    "Nợ vay dài hạn": ("Vay và nợ thuê tài chính dài hạn", "Vay dài hạn", "Long-term Borrowings"),
    "EBITDA": ("Earnings Before Interest Taxes Depreciation and Amortization",),
    "TỔNG TÀI SẢN": ("TỔNG CỘNG TÀI SẢN", "Total Assets"),
    "VỐN CHỦ SỞ HỮU": ("Owners' Equity", "Total Equity", "Equity"),
    "cho vay margin": (
        "Cho vay giao dịch ký quỹ",
        "Cho vay hoạt động giao dịch ký quỹ",
        # VCI broker balance sheet: margin lending + advances (Circular 210 line).
        "Các khoản cho vay",
        "Margin Lending",
        "Margin Loans",
    ),
    "Doanh thu môi giới": ("Doanh thu nghiệp vụ môi giới chứng khoán", "Brokerage Revenue"),
    "FVTPL": (
        "Lãi/lỗ thuần từ tài sản tài chính ghi nhận thông qua lãi/lỗ",
        "Net Profit From FVTPL",
        "FVTPL Profit",
    ),
    "Lãi FVTPL": ("Lãi từ các tài sản tài chính ghi nhận thông qua lãi/lỗ ( FVTPL)",),
    "Lỗ FVTPL": ("Lỗ các tài sản tài chính ghi nhận thông qua lãi lỗ (FVTPL)",),
    "ROE": (
        "ROE bình quân 4 quý gần nhất",
        "Tỷ suất lợi nhuận trên vốn chủ sở hữu bình quân (ROEA)",
        "ROE (%)",
        "ROEA",
    ),
    "ROA": (
        "ROA bình quân 4 quý gần nhất",
        "Tỷ suất sinh lợi trên tổng tài sản bình quân (ROAA)",
        "ROA (%)",
        "ROAA",
    ),
    "P/E": (
        "Chỉ số giá thị trường trên thu nhập (P/E)",
        "Price to Earnings",
        "P/E (x)",
    ),
    "P/B": ("Chỉ số giá thị trường trên giá trị sổ sách (P/B)", "P/B (x)", "Price to Book"),
    "NIM": (
        "Net Interest Margin",
        "NIM (%)",
        "Tỷ lệ thu nhập lãi thuần",
    ),
    "NPL": (
        "Non-performing Loan Ratio",
        "NPL (%)",
        "Tỷ lệ nợ xấu",
    ),
    "NPL Coverage": (
        "Loan Loss Coverage",
        "NPL Coverage (%)",
        "Tỷ lệ bao phủ nợ xấu",
        "Loan Loss Reserves/NPLs",
    ),
    "CIR": (
        "Cost to Income Ratio",
        "CIR (%)",
        "Cost/Income Ratio",
        "Tỷ lệ chi phí hoạt động trên thu nhập hoạt động",
    ),
    "CASA": (
        "CASA (%)",
        "Current Account Savings Account Ratio",
        "CASA Ratio",
        "Tỷ lệ tiền gửi không kỳ hạn",
    ),
    # Bank income statement lines for CIR (VCI labels; banks only use this metric).
    "Chi phí hoạt động NH": ("Chi phí quản lý doanh nghiệp", "Chi phí hoạt động"),
    "TN hoạt động NH": ("Tổng thu nhập hoạt động",),
    # Customer loans: gross line first (banks with net + gross rows), else the single line.
    "Cho vay KH gộp": ("Cho vay khách hàng [Loans and advances to customers]",),
    "Cho vay KH": ("Cho vay khách hàng",),
    "DIO": ("Days Inventory Outstanding", "Số ngày tồn kho bình quân"),
    "Cash Cycle": ("Cash Cycle", "Chu kỳ tiền mặt"),
    "EPS": ("Lãi cơ bản trên cổ phiếu (VND)", "Basic EPS"),
    "Số cổ phiếu": ("Outstanding Shares (mil)", "Outstanding Shares"),
    # Key differs from every label: a key equal to "Tiền" would also match the cash-only row.
    "Tiền và TĐT": ("Tiền và tương đương tiền", "Cash and cash equivalents"),
    # Profit attributable to the parent: corporate / bank / broker statement labels.
    "LNST cổ đông mẹ": (
        "Lợi nhuận của Cổ đông của Công ty mẹ",
        "Cổ đông của Công ty mẹ",
        "Lợi nhuận sau thuế phân bổ cho chủ sở hữu",
        "Lợi nhuận sau thuế của cổ đông công ty mẹ",
    ),
    # Current label first; corporates keep the pre-2015 label filled with 0.0, banks only
    # have the old one. Tried in this order (see _parent_equity), never mixed.
    "Lợi ích CĐKKS": ("Lợi ích cổ đông không kiểm soát",),
    "Lợi ích CĐ thiểu số": ("Lợi ích của cổ đông thiểu số",),
}


def _label(value: str) -> str:
    """Strip source numbering while retaining the complete semantic name."""
    import re
    import unicodedata

    text = unicodedata.normalize("NFC", str(value)).strip().casefold()
    text = re.sub(r"^\s*(?:[ivx]+\.|\d+[.)])\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _get_period_columns(df: pd.DataFrame, quarterly_only: bool = False) -> list[str]:
    """Sort dated periods; quarterly calculations never count annual columns."""
    import re

    columns = [str(c) for c in df.columns if re.fullmatch(r"\d{4}-Q[1-4]", str(c))]
    if not columns and not quarterly_only:
        columns = [str(c) for c in df.columns if re.fullmatch(r"\d{4}", str(c))]
    return sorted(columns, reverse=True)


def _find_row(df: pd.DataFrame | None, keyword: str) -> pd.Series | None:
    """Find a row by keyword/alias; when multiple rows match, pick the freshest.

    If exactly one row matches, return it.  If multiple rows match (typically
    because old and new SDK label vintages both exist), select the row whose
    max period column is most recent.  This avoids silently returning stale
    2018 data when recent 2025+ data is available under a different label.
    """
    if df is None or df.empty:
        return None
    candidates = {_label(keyword), *(_label(v) for v in LABELS.get(keyword, ()))}
    mask = pd.Series(False, index=df.index)
    for column in ("item", "item_en"):
        if f"_norm_{column}" in df:  # labels normalized once by normalize_labels()
            mask |= df[f"_norm_{column}"].isin(candidates)
        elif column in df:
            mask |= df[column].map(_label).isin(candidates)
    matched = df.loc[mask]
    if len(matched) == 0:
        return None
    if len(matched) == 1:
        return matched.iloc[0]
    # Multiple matches — pick the one with the most recent period column.
    periods = _get_period_columns(df)
    if not periods:
        logger.warning(
            "Multiple rows match '%s' but no period columns found; returning None", keyword
        )
        return None
    best_idx = None
    best_period = ""
    tied_rows = []
    for idx in matched.index:
        row = matched.loc[idx]
        for p in periods:
            val = _value(row, p)
            if val is not None:
                if p > best_period:
                    best_period = p
                    best_idx = idx
                    tied_rows = [row]
                elif p == best_period:
                    tied_rows.append(row)
                break  # only need max period per row
    if best_idx is not None:
        if any(
            _value(row, best_period) != _value(tied_rows[0], best_period)
            or row.get("unit") != tied_rows[0].get("unit")
            for row in tied_rows[1:]
        ):
            return None
        logger.info(
            "Multiple rows match '%s'; selected row with latest period %s",
            keyword,
            best_period,
        )
        return matched.loc[best_idx]
    logger.warning("Multiple rows match '%s' but none have valid period data", keyword)
    return None


def _value(row: pd.Series, period: str) -> float | None:
    try:
        value = float(row[period])
        return value if np.isfinite(value) else None
    except (KeyError, TypeError, ValueError):
        return None


def _latest_shared_period(*tables: pd.DataFrame) -> str | None:
    """All statement operands must describe their latest same fiscal period."""
    latest = [(_get_period_columns(df) or [None])[0] for df in tables]
    return latest[0] if latest and latest[0] is not None and len(set(latest)) == 1 else None


def _row_unit(df: pd.DataFrame, row: pd.Series) -> str | None:
    for name in ("unit", "original_unit"):
        value = row.get(name)
        if (
            value is not None
            and pd.notna(value)
            and str(value)
            in {
                "ratio",
                "percent",
                "multiple",
                "days",
                "shares",
                "VND",
                "million_VND",
                "billion_VND",
            }
        ):
            return str(value)
    return None


def _compute_yoy(df, keyword, label):
    row = _find_row(df, keyword)
    if row is None:
        return None, f"Exact {label} metric is missing or ambiguous"
    periods = _get_period_columns(df, quarterly_only=True)
    if not periods:
        return None, "No quarterly periods"
    current_period = periods[0]
    prior_period = f"{int(current_period[:4]) - 1}{current_period[4:]}"
    current, previous = _value(row, current_period), _value(row, prior_period)
    if current is None or previous is None or previous == 0:
        return None, f"Missing/invalid same-quarter YoY inputs: {current_period}, {prior_period}"
    return (current - previous) / abs(previous), None


def _max_ratio_age(requirements: dict[str, Any] | None) -> int | None:
    """Oldest acceptable ratio period, in days, measured from fiscal period end."""
    if not requirements or "fundamental_stale_days" not in requirements:
        return None
    return int(requirements["fundamental_stale_days"]) + int(
        requirements.get("quarter_publication_lag_days", 0)
    )


def _period_end(label: str) -> date:
    year = int(label[:4])
    month = int(label[-1]) * 3 if "-Q" in label else 12
    return date(year, month, calendar.monthrange(year, month)[1])


def _stale_reason(period: str, as_of: date | None, max_age: int | None) -> str | None:
    """Reject a period that is in the future or older than the configured freshness."""
    if as_of is None:
        return None
    end = _period_end(period)
    if end > as_of:
        return f"Period {period} ends after analysis date {as_of}"
    if max_age is not None and (as_of - end).days > max_age:
        return f"Latest period {period} is stale at {as_of} (> {max_age} days)"
    return None


def _compute_net_fvtpl_yoy(income):
    """Same-quarter YoY of net FVTPL result = gain line + loss line (loss is negative)."""
    gain, loss = _find_row(income, "Lãi FVTPL"), _find_row(income, "Lỗ FVTPL")
    if gain is None or loss is None:
        return _compute_yoy(income, "FVTPL", "fvtpl_profit")
    periods = _get_period_columns(income, quarterly_only=True)
    if not periods:
        return None, "No quarterly periods"
    current_period = periods[0]
    prior_period = f"{int(current_period[:4]) - 1}{current_period[4:]}"
    values = [_value(row, p) for p in (current_period, prior_period) for row in (gain, loss)]
    if any(v is None for v in values):
        return None, f"Missing FVTPL gain/loss for {current_period}, {prior_period}"
    current, previous = values[0] + values[1], values[2] + values[3]
    if previous == 0:
        return None, "Prior-year net FVTPL is zero"
    return (current - previous) / abs(previous), None


def _extract_ratio(ratio, keyword, as_of=None, max_age=None, absolute=False, allow_zero=False):
    """Read a ratio from the newest fiscal period only; stale/placeholder values are N/A.

    ``allow_zero`` is for quantities where 0 is a real value (cash cycle in days); the
    placeholder rule still applies to every ratio where VCI uses 0.0 for "not applicable".
    """
    row = _find_row(ratio, keyword)
    if row is None:
        return None, f"Exact ratio {keyword} is missing or ambiguous"
    periods = _get_period_columns(ratio)
    if not periods:
        return None, f"No dated {keyword} periods"
    stale = _stale_reason(periods[0], as_of, max_age)
    if stale is not None:
        return None, f"{keyword}: {stale}"
    value = _value(row, periods[0])
    if value is None:
        return None, f"Latest {keyword} ({periods[0]}) is unavailable"
    if value == 0 and not allow_zero:
        # VCI fills non-applicable ratios with exact 0.0 (e.g. NIM of a broker).
        return None, f"{keyword} ({periods[0]}) is a source zero placeholder"
    if absolute:
        value = abs(value)
    unit = _row_unit(ratio, row)
    labels = str(row.get("item", "")) + str(row.get("item_en", ""))
    if unit == "percent":
        return value / 100, None
    if unit in {"ratio", "multiple", "days"}:
        return value, None
    if row.get("unit") == "SOURCE_NATIVE_UNVERIFIED":
        return None, f"{keyword} provider unit is unverified; SDK printed labels are not units"
    if "%" in labels:
        return value / 100, None
    return None, f"{keyword} ratio unit is unverified; magnitude is not used to guess percent"


def _same_table_ratio(df, numerator, denominator):
    first, second = _find_row(df, numerator), _find_row(df, denominator)
    if first is None or second is None:
        return None, f"Exact {numerator}/{denominator} inputs missing or ambiguous"
    units = (_row_unit(df, first), _row_unit(df, second))
    if units[0] is not None and units[1] is not None and units[0] != units[1]:
        return None, "Monetary units differ; operands cannot be divided without conversion"
    periods = _get_period_columns(df)
    a, b = (_value(first, periods[0]), _value(second, periods[0])) if periods else (None, None)
    if a is None or b is None or b <= 0:
        return None, "Latest same-period operands missing/invalid"
    return a / b, None


def _compute_margin(income):
    return _same_table_ratio(income, "Lợi nhuận sau thuế", "Doanh thu thuần")


def _compute_gross_margin(income):
    value, reason = _same_table_ratio(income, "Giá vốn", "Doanh thu thuần")
    return (1 - abs(value), None) if value is not None else (None, reason)


def _compute_cir(income):
    """Bank CIR = |operating expenses| / total operating income, both summed over 4 quarters.

    Bank income statements (Circular 49 layout) report operating expenses as a negative
    line; a non-positive operating income makes the ratio meaningless.
    """
    period = _latest_quarter(income)
    opex, revenue = _find_row(income, "Chi phí hoạt động NH"), _find_row(income, "TN hoạt động NH")
    if period is None or opex is None or revenue is None:
        return None, "Operating expense or total operating income line missing/ambiguous"
    if _row_unit(income, opex) != "VND" or _row_unit(income, revenue) != "VND":
        return None, "Operating expense / income units unverified"
    cost, total = _ttm(opex, period), _ttm(revenue, period)
    if cost is None or total is None:
        return None, f"Need 4 quarters of operating expense and income ending {period}"
    if total <= 0:
        return None, "Total operating income not positive: CIR not meaningful"
    return abs(cost) / total, None


def _compute_pe_relative(ratio, min_quarters=12, as_of=None, max_age=None):
    row = _find_row(ratio, "P/E")
    periods = _get_period_columns(ratio, quarterly_only=True) if ratio is not None else []
    if row is None or not periods:
        return None, "Exact P/E history missing or ambiguous"
    stale = _stale_reason(periods[0], as_of, max_age)
    if stale is not None:
        return None, f"P/E: {stale}"
    current = _value(row, periods[0])
    year, quarter = int(periods[0][:4]), int(periods[0][-1])
    expected = []
    for _ in range(min_quarters):
        expected.append(f"{year}-Q{quarter}")
        quarter -= 1
        if quarter == 0:
            year -= 1
            quarter = 4
    values = [_value(row, p) for p in expected]
    if (
        current is None
        or current <= 0
        or any(p not in periods for p in expected)
        or any(v is None or v <= 0 for v in values)
    ):
        return None, f"Need {min_quarters} valid quarterly P/E values including latest"
    return current / float(np.median(values)), None


def _ttm(row, period):
    if "-Q" not in period:
        return _value(row, period)
    y, q = int(period[:4]), int(period[-1])
    periods = []
    for _ in range(4):
        periods.append(f"{y}-Q{q}")
        q -= 1
        if q == 0:
            y -= 1
            q = 4
    values = [_value(row, p) for p in periods]
    return sum(values) if all(v is not None for v in values) else None


def _compute_inventory_turnover(income, balance):
    cogs, inventory = _find_row(income, "Giá vốn"), _find_row(balance, "Hàng tồn kho")
    period = (
        _latest_shared_period(income, balance)
        if income is not None and balance is not None
        else None
    )
    if cogs is None or inventory is None or period is None:
        return None, "Inventory turnover needs exact matched fiscal periods"
    prior = f"{int(period[:4]) - 1}{period[4:]}"
    latest, old = _value(inventory, period), _value(inventory, prior)
    total = _ttm(cogs, period)
    if total is None or latest is None or old is None or latest + old <= 0:
        return None, "TTM COGS and beginning/end inventory are required"
    return abs(total) / ((latest + old) / 2), None


def _cross_ratio(first_table, second_table, first_label, second_label, absolute_denominator=False):
    first, second = _find_row(first_table, first_label), _find_row(second_table, second_label)
    period = (
        _latest_shared_period(first_table, second_table)
        if first_table is not None and second_table is not None
        else None
    )
    if first is None or second is None or period is None:
        return None, "Exact inputs must match the latest fiscal period"
    a, b = _value(first, period), _value(second, period)
    first_unit, second_unit = _row_unit(first_table, first), _row_unit(second_table, second)
    if first_unit is None or first_unit != second_unit:
        return None, "Cross-statement monetary units are unverified or differ"
    if a is None or b is None or b == 0:
        return None, "Matched-period inputs missing or invalid"
    return a / (abs(b) if absolute_denominator else b), None


def _compute_cfo_profit(cashflow, income):
    value, reason = _cross_ratio(cashflow, income, "CFO", "Lợi nhuận sau thuế")
    profit = _find_row(income, "Lợi nhuận sau thuế")
    periods = _get_period_columns(income) if income is not None else []
    if profit is not None and periods and (_value(profit, periods[0]) or 0) <= 0:
        return None, "CFO/profit requires positive profit; a loss cannot produce a favorable ratio"
    return value, reason


def _compute_cfo_capex(cashflow):
    value, reason = _same_table_ratio(cashflow, "CFO", "CAPEX")
    # CAPEX may be represented as negative cash outflow.
    if value is None:
        first, second = _find_row(cashflow, "CFO"), _find_row(cashflow, "CAPEX")
        periods = _get_period_columns(cashflow) if cashflow is not None else []
        if first is not None and second is not None and periods:
            a, b = _value(first, periods[0]), _value(second, periods[0])
            if a is not None and b is not None and b != 0:
                return a / abs(b), None
    return (value, None) if value is not None else (None, reason)


def _compute_debt_ebitda(balance, income, ratio=None):
    ebitda, ebitda_table, already_ttm = _find_row(income, "EBITDA"), income, False
    if ebitda is None and ratio is not None and not ratio.empty:
        # VCI publishes EBITDA only in its ratio table, already trailing-twelve-month (VND).
        ebitda, ebitda_table, already_ttm = _find_row(ratio, "EBITDA"), ratio, True
    period = (
        _latest_shared_period(balance, ebitda_table)
        if balance is not None and ebitda_table is not None
        else None
    )
    if ebitda is None or period is None:
        return None, (
            "Verified interest-bearing debt and EBITDA with matching period are required; "
            "total liabilities/pre-tax profit are not proxies"
        )
    total, unit, reason = _interest_bearing_debt(balance, period)
    if reason is not None:
        return None, reason
    if unit is None or unit != _row_unit(ebitda_table, ebitda):
        return None, "Debt/EBITDA monetary units are unverified or differ"
    denominator = _value(ebitda, period) if already_ttm else _ttm(ebitda, period)
    if total is None or total < 0 or denominator is None or denominator <= 0:
        return None, "Need debt and positive annual/TTM EBITDA"
    return total / denominator, None


def _interest_bearing_debt(balance, period):
    """Total borrowings, or short + long borrowings, at one fiscal period."""
    debt = _find_row(balance, "Nợ vay")
    if debt is not None:
        return _value(debt, period), _row_unit(balance, debt), None
    short = _find_row(balance, "Nợ vay ngắn hạn")
    long = _find_row(balance, "Nợ vay dài hạn")
    if short is None or long is None:
        return None, None, "Total interest-bearing debt or both short/long borrowings are required"
    unit = _row_unit(balance, short)
    if unit is None or unit != _row_unit(balance, long):
        return None, None, "Short/long borrowing units are unverified or differ"
    a, b = _value(short, period), _value(long, period)
    total = a + b if a is not None and b is not None and a >= 0 and b >= 0 else None
    return total, unit, None


def _latest_stale(ratio, as_of, max_age):
    periods = (
        _get_period_columns(ratio, quarterly_only=True)
        if ratio is not None and not ratio.empty
        else []
    )
    if not periods:
        return "No dated ratio periods"
    stale = _stale_reason(periods[0], as_of, max_age)
    return f"Valuation: {stale}" if stale else None


def _latest_quarter(df) -> str | None:
    periods = _get_period_columns(df, quarterly_only=True) if df is not None else []
    return periods[0] if periods else None


def _shares_at(ratio, period):
    row = _find_row(ratio, "Số cổ phiếu")
    if row is None or _row_unit(ratio, row) != "shares":
        return None, "Outstanding share count missing or unit unverified"
    value = _value(row, period)
    if value is None or value <= 0:
        return None, f"Outstanding shares missing for {period}"
    return value, None


def _market_cap(ratio, price_vnd, period):
    """Market cap from a point-in-time close (VND) x VCI share count of ``period``."""
    if price_vnd is None or not np.isfinite(price_vnd) or price_vnd <= 0:
        return None, "No verified close on/before as_of"
    shares, reason = _shares_at(ratio, period)
    return (price_vnd * shares, None) if shares is not None else (None, reason)


def _parent_equity(balance, period):
    equity = _find_row(balance, "VỐN CHỦ SỞ HỮU")
    minority = _find_row(balance, "Lợi ích CĐKKS")
    if minority is None:
        minority = _find_row(balance, "Lợi ích CĐ thiểu số")
    if equity is None or minority is None:
        return None, "Equity or minority-interest line missing/ambiguous"
    if _row_unit(balance, equity) != "VND" or _row_unit(balance, minority) != "VND":
        return None, "Equity units unverified"
    total, other = _value(equity, period), _value(minority, period)
    if total is None or other is None:
        return None, f"Equity or minority interest missing for {period}"
    return total - other, None


def _parent_profit_ttm(income, period):
    row = _find_row(income, "LNST cổ đông mẹ")
    if row is None:
        return None, "Parent-attributable profit line missing/ambiguous"
    total = _ttm(row, period)
    return (total, None) if total is not None else (None, f"Need 4 quarters ending {period}")


def _net_debt(balance, period):
    debt, unit, reason = _interest_bearing_debt(balance, period)
    cash_row = _find_row(balance, "Tiền và TĐT")
    if reason is not None or debt is None:
        return None, reason or f"Borrowings missing for {period}"
    if cash_row is None or _row_unit(balance, cash_row) != unit:
        return None, "Cash line missing or unit differs from borrowings"
    cash = _value(cash_row, period)
    return (debt - cash, None) if cash is not None else (None, f"Cash missing for {period}")


def _ttm_ebitda(ratio, period):
    row = _find_row(ratio, "EBITDA")
    if row is None or _row_unit(ratio, row) != "VND":
        return None, "VCI TTM EBITDA missing or unit unverified"
    value = _value(row, period)
    if value is None or value <= 0:
        return None, "EBITDA missing or not positive: multiple not meaningful"
    return value, None


def _compute_pb(ratio, balance, price_vnd):
    period = _latest_quarter(balance)
    if period is None or period != _latest_quarter(ratio):
        return None, "Balance sheet and share count must share the latest quarter"
    cap, reason = _market_cap(ratio, price_vnd, period)
    equity, equity_reason = _parent_equity(balance, period)
    if cap is None or equity is None:
        return None, reason or equity_reason
    if equity <= 0:
        return None, "Parent equity not positive: P/B not meaningful"
    return cap / equity, None


def _compute_pe(ratio, income, price_vnd, period=None):
    period = period or _latest_quarter(income)
    if period is None or (ratio is not None and period not in ratio.columns):
        return None, "Income statement and share count must share the latest quarter"
    cap, reason = _market_cap(ratio, price_vnd, period)
    profit, profit_reason = _parent_profit_ttm(income, period)
    if cap is None or profit is None:
        return None, reason or profit_reason
    if profit <= 0:
        return None, "TTM parent profit not positive: P/E not meaningful"
    return cap / profit, None


def _compute_ev_ebitda(ratio, balance, price_vnd):
    period = _latest_quarter(balance)
    if period is None or period != _latest_quarter(ratio):
        return None, "Balance sheet and ratio table must share the latest quarter"
    cap, reason = _market_cap(ratio, price_vnd, period)
    net_debt, debt_reason = _net_debt(balance, period)
    ebitda, ebitda_reason = _ttm_ebitda(ratio, period)
    if cap is None or net_debt is None or ebitda is None:
        return None, reason or debt_reason or ebitda_reason
    return (cap + net_debt) / ebitda, None


def _compute_net_debt_ebitda(balance, ratio):
    period = _latest_quarter(balance)
    if period is None or period != _latest_quarter(ratio):
        return None, "Balance sheet and ratio table must share the latest quarter"
    net_debt, debt_reason = _net_debt(balance, period)
    ebitda, ebitda_reason = _ttm_ebitda(ratio, period)
    if net_debt is None or ebitda is None:
        return None, debt_reason or ebitda_reason
    return net_debt / ebitda, None


def _compute_pe_relative_history(ratio, income, price_vnd, price_at, requirements):
    """Current P/E / median P/E at the previous 12-20 quarter ends (company's own history)."""
    current, reason = _compute_pe(ratio, income, price_vnd)
    if current is None:
        return None, reason
    if price_at is None:
        return None, "Price history needed for P/E-history comparison"
    minimum = int((requirements or {}).get("valuation_history_quarters", 12))
    periods = _get_period_columns(income, quarterly_only=True)[1:21]
    history = []
    for period in periods:
        value, _ = _compute_pe(ratio, income, price_at(_period_end(period)), period=period)
        if value is not None:
            history.append(value)
    if len(history) < minimum:
        return None, f"Need {minimum} positive historical P/E values, have {len(history)}"
    return current / float(np.median(history)), None


def _truncate(df, period):
    """The table as known at ``period``: drop fiscal columns ending after it."""
    if df is None or df.empty:
        return df
    end = _period_end(period)
    import re

    keep = [
        c
        for c in df.columns
        if not re.fullmatch(r"\d{4}(-Q[1-4])?", str(c)) or _period_end(str(c)) <= end
    ]
    return df[keep]


def _compute_leverage(balance):
    return _same_table_ratio(balance, "TỔNG TÀI SẢN", "VỐN CHỦ SỞ HỮU")


def _compute_margin_equity(balance):
    return _same_table_ratio(balance, "cho vay margin", "VỐN CHỦ SỞ HỮU")


@dataclass(frozen=True)
class IndicatorInput:
    """One indicator of one stock before peer scoring: value, period and own history."""

    metric: str
    value: float | None
    reason: str | None
    period: str | None
    history: tuple[float, ...] = ()
    history_dropped: int = 0


def _statement_latest(table) -> str | None:
    periods = _get_period_columns(table, quarterly_only=True) if table is not None else []
    return periods[0] if periods else None


def compute_fa_inputs(
    statements: dict[str, pd.DataFrame],
    sector: str,
    sector_metrics: dict[str, Any],
    requirements: dict[str, Any] | None,
    as_of: date | None,
    price_at=None,
) -> dict[str, IndicatorInput]:
    """Value every indicator of the sector's static set, plus the company's own history.

    ``price_at(date)`` returns the close in VND on/before a date (None if unknown). The
    history of an indicator is its value at each of the previous ``own_history_max_quarters``
    quarter ends, computed from the statements truncated at that quarter, so it never uses
    a later period. Values outside the plausible range are not used.
    """
    from backend.app.core.config import sector_rules

    method = sector_metrics["method"]
    rules = sector_rules(sector_metrics, sector)
    statements = {k: normalize_labels(v) for k, v in statements.items()}
    income, balance, cashflow, ratio = (
        statements.get(k) for k in ("income", "balance", "cashflow", "ratio")
    )
    current_price = price_at(as_of) if price_at is not None and as_of is not None else None
    anchor = _statement_latest(ratio) or _statement_latest(income) or _statement_latest(balance)
    quarters = (
        [p for p in _get_period_columns(ratio, quarterly_only=True) if p < anchor]
        if anchor and ratio is not None and not ratio.empty
        else []
    )[: int(method["own_history_max_quarters"])]
    # Own history: each past quarter's statements are truncated once, then every indicator
    # of the set is valued on that cut (the cut never contains a later fiscal period).
    histories: dict[str, list[float]] = {m: [] for m in rules}
    dropped: dict[str, int] = dict.fromkeys(rules, 0)
    for past in quarters:
        cut = {k: _truncate(v, past) for k, v in statements.items()}
        past_price = price_at(_period_end(past)) if price_at is not None else None
        for metric, rule in rules.items():
            if not rule.own_history:
                continue
            old, _ = extract_metric_from_financials(
                cut.get("income"),
                cut.get("balance"),
                cut.get("cashflow"),
                cut.get("ratio"),
                metric,
                sector,
                None,
                None,
                price_vnd=past_price,
            )
            if old is None:
                continue
            if rule.plausible and not rule.plausible[0] <= old <= rule.plausible[1]:
                dropped[metric] += 1
                continue
            histories[metric].append(old)
    output: dict[str, IndicatorInput] = {}
    for metric, rule in rules.items():
        value, reason = extract_metric_from_financials(
            income,
            balance,
            cashflow,
            ratio,
            metric,
            sector,
            requirements,
            as_of,
            price_vnd=current_price,
            price_at=price_at,
        )
        period = _metric_period(metric, statements)
        if (
            value is not None
            and rule.plausible
            and not (rule.plausible[0] <= value <= rule.plausible[1])
        ):
            value, reason = (
                None,
                (f"OUT_OF_PLAUSIBLE_RANGE: {value:.6g} outside {list(rule.plausible)}"),
            )
        output[metric] = IndicatorInput(
            metric, value, reason, period, tuple(histories[metric]), dropped[metric]
        )
    return output


def normalize_labels(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Add normalized label columns once so repeated row lookups skip re-normalizing."""
    if df is None or df.empty or "_norm_item" in df:
        return df
    df = df.copy()
    for column in ("item", "item_en"):
        if column in df:
            df[f"_norm_{column}"] = df[column].map(_label)
    return df


def _metric_period(metric: str, statements: dict[str, pd.DataFrame]) -> str | None:
    table = {
        "revenue_yoy": "income",
        "profit_yoy": "income",
        "eps_yoy": "income",
        "net_margin": "income",
        "gross_margin": "income",
        "brokerage_revenue_yoy": "income",
        "fvtpl_profit_yoy": "income",
        "pe": "income",
        "pe_relative_history": "income",
        "inventory_turnover": "balance",
        "margin_equity": "balance",
        "leverage": "balance",
        "pb": "balance",
        "ev_ebitda": "balance",
        "net_debt_ebitda": "balance",
    }.get(metric, "ratio")
    return _statement_latest(statements.get(table))


def _better_share(value: float, others: list[float], direction: str) -> float:
    """Share of ``others`` the value beats (ties count half), direction-aware, in [0, 1]."""
    if not others:
        return float("nan")
    if direction == "higher":
        worse = sum(1 for o in others if o < value)
    else:
        worse = sum(1 for o in others if o > value)
    ties = sum(1 for o in others if o == value)
    return (worse + 0.5 * ties) / len(others)


def score_fa_group(
    inputs: dict[str, dict[str, IndicatorInput]],
    sectors: dict[str, str],
    sector_metrics: dict[str, Any],
    as_of: date | None = None,
    source: str = "vnstock/VCI",
) -> dict[str, FAResult]:
    """Score every stock's FA against its sector group with the static, documented rules.

    Group >= percentile_min_peers valid values: percentile among peers. Otherwise
    absolute (clipped = winsorized) blended with own-history percentile; history shorter
    than own_history_min_quarters makes the indicator unavailable. Missing indicators are
    never zero and never reweighted: the stock is PARTIAL_ANALYSIS with no FA score.
    """
    from backend.app.analysis.ta import normalize_metric
    from backend.app.core.config import sector_rules

    method = sector_metrics["method"]
    min_peers = int(method["percentile_min_peers"])
    min_history = int(method["own_history_min_quarters"])
    blend = method["small_group_blend"]
    generic = set(sector_metrics.get("generic_sectors", []))
    margin_rule = sector_metrics.get("volatile_margin") or {}
    cyclical_sectors = sector_metrics.get("cyclical_sectors") or {}
    results: dict[str, FAResult] = {}
    for symbol, values in inputs.items():
        sector = sectors[symbol]
        set_name = sector_metrics["sector_sets"][sector]
        rules = sector_rules(sector_metrics, sector)
        peers = [s for s in inputs if sectors[s] == sector]
        breakdown: dict[str, Any] = {}
        missing: list[str] = []
        flags: set[str] = set()
        if sector in generic:
            flags.add("GENERIC_SECTOR_SET")
        check = _margin_check(values, rules, margin_rule, min_history)
        capping = check.get("peak") and check.get("enabled")
        capped = set(check["capped_metrics"]) if capping else set()
        if check.get("volatile"):
            flags.add("VOLATILE_MARGIN")
        if capping:
            flags.add("MARGIN_PEAK_CAP")
        if check and check.get("volatile") is None:
            flags.add("MARGIN_CHECK_UNAVAILABLE")
        # Sector-level label only once the reviewed list is approved (informational, no score).
        if cyclical_sectors.get("approved") and sector in cyclical_sectors.get("sectors", []):
            flags.add("CYCLICAL_SECTOR")
        covered, total, uncapped_total = 0.0, 0.0, 0.0
        for metric, rule in rules.items():
            item = values[metric]
            entry: dict[str, Any] = {
                "value": item.value,
                "weight": rule.weight,
                "unit": rule.unit,
                "direction": rule.direction,
                "period": item.period,
                "as_of": as_of.isoformat() if as_of else None,
                "source": source if rule.source == "vci" else f"tính từ {source}",
                "inputs": list(rule.inputs),
                "formula": rule.formula,
                "basis": rule.basis,
            }
            if item.value is None:
                missing.append(metric)
                breakdown[metric] = {**entry, "score": None, "status": "N/A", "reason": item.reason}
                continue
            peer_values = [
                inputs[p][metric].value for p in peers if inputs[p][metric].value is not None
            ]
            if len(peer_values) >= min_peers:
                others = list(peer_values)
                others.remove(item.value)
                score = 100.0 * _better_share(item.value, others, rule.direction)
                entry.update(mode="sector_percentile", peers=len(peer_values))
            else:
                flags.add("LOW_CONFIDENCE")
                absolute = float(normalize_metric(item.value, rule))
                if not rule.own_history:
                    score = absolute
                    entry.update(mode="absolute", absolute_score=round(absolute, 4))
                elif len(item.history) < min_history:
                    missing.append(metric)
                    breakdown[metric] = {
                        **entry,
                        "score": None,
                        "status": "N/A",
                        "reason": (
                            f"HISTORY_SHORT: {len(item.history)}/{min_history} quý lịch sử "
                            "(nhóm ngành < 5 mã cần so với lịch sử công ty)"
                        ),
                        "history_quarters": len(item.history),
                    }
                    continue
                else:
                    history = 100.0 * _better_share(item.value, list(item.history), rule.direction)
                    score = blend["absolute"] * absolute + blend["own_history"] * history
                    entry.update(
                        mode="absolute+own_history",
                        absolute_score=round(absolute, 4),
                        own_history_score=round(history, 4),
                        history_quarters=len(item.history),
                        history_median=round(float(np.median(item.history)), 6),
                        history_dropped=item.history_dropped,
                    )
            uncapped_total += round(score, 4) * rule.weight
            if metric in capped and score > check["cap_score"]:
                entry["margin_cap"] = {"uncapped_score": round(score, 4), **check["signal"]}
                score = float(check["cap_score"])
            score = round(score, 4)
            covered += rule.weight
            total += score * rule.weight
            breakdown[metric] = {
                **entry,
                "score": score,
                "status": "OK",
                "weighted_contribution": round(score * rule.weight, 4),
            }
        excluded = sector_metrics["sets"][set_name].get("excluded", {})
        reasons = [f"Thiếu chỉ tiêu FA: {', '.join(missing)}"] if missing else []
        if not covered:
            status, score_value = "INSUFFICIENT_DATA", None
            reasons.append("Không chỉ tiêu FA nào tính được")
        elif missing:
            status, score_value = "PARTIAL_ANALYSIS", None
            reasons.append(
                f"Độ phủ trọng số {covered:.0%}: không phân bổ lại trọng số theo quy tắc"
            )
        else:
            status, score_value = "COMPLETE", round(min(100.0, max(0.0, total)), 4)
        before_cap = (
            round(min(100.0, max(0.0, uncapped_total)), 4) if score_value is not None else None
        )
        breakdown["_summary"] = {
            "sector": sector,
            "indicator_set": set_name,
            "set_reason": sector_metrics["sets"][set_name].get("reason"),
            "excluded_indicators": excluded,
            "total_weight_covered": round(covered, 4),
            "missing": missing,
            "flags": sorted(flags),
            "peers_in_sector": len(peers),
            "margin_check": check or None,
            "score_before_margin_cap": before_cap,
            "final_score": score_value,
        }
        results[symbol] = FAResult(score_value, status, reasons, breakdown)
    return results


MARGIN_MEASURES = ("cv", "std_pp", "mad_pp")


def margin_dispersion(history) -> dict[str, float | None]:
    """Three dispersion measures of a margin history (fractions; 0.04 = 4 percentage points).

    cv = population std / |mean| (undefined, None, when mean <= 0: it explodes near zero);
    std_pp = population std; mad_pp = 1.4826 x median absolute deviation (robust: a few
    one-off quarters barely move it).
    """
    values = np.asarray(history, dtype=float)
    mean, median = float(values.mean()), float(np.median(values))
    std = float(values.std())
    return {
        "cv": std / mean if mean > 0 else None,
        "std_pp": std,
        "mad_pp": 1.4826 * float(np.median(np.abs(values - median))),
        "mean": mean,
        "median": median,
    }


def _margin_check(
    values: dict[str, IndicatorInput],
    rules: dict[str, Any],
    rule: dict[str, Any],
    min_history: int,
) -> dict[str, Any]:
    """Volatile-margin and peak test from the stock's own margin history.

    {} when the rule is not configured or the set has no margin signal (banking,
    securities). ``volatile`` / ``peak`` are True/False, or None when the margin or its
    previous-quarter history is too short to judge. The decision uses ``measure``: one of
    the three measures, or ``vote`` (volatile when at least ``min_votes`` of them say so);
    all three measures are reported.
    """
    if not rule:
        return {}
    signal = next((m for m in rule["signal"] if m in rules), None)
    if signal is None:
        return {}
    measure = rule["measure"]
    result: dict[str, Any] = {
        "enabled": rule["enabled"],
        "validation": rule.get("validation"),
        "reason": rule.get("reason"),
        "measure": measure,
        "threshold": rule["thresholds"] if measure == "vote" else rule["thresholds"][measure],
        "peak_percentile": rule["peak_percentile"],
        "cap_score": rule["cap_score"],
        "capped_metrics": [m for m in rule["capped_metrics"] if m in rules],
        "volatile": None,
        "peak": None,
        "signal": {"metric": signal},
    }
    item = values.get(signal)
    if item is None or item.value is None or len(item.history) < min_history:
        result["signal"]["note"] = "Thiếu biên lợi nhuận hoặc lịch sử < số quý tối thiểu"
        return result
    stats = margin_dispersion(item.history)
    by_measure = {
        name: (
            stats["mean"] <= 0 if stats[name] is None else stats[name] >= rule["thresholds"][name]
        )
        for name in MARGIN_MEASURES
    }
    votes = sum(by_measure.values())
    if measure == "vote":
        result["volatile"] = votes >= rule["min_votes"]
        result["min_votes"] = rule["min_votes"]
    else:
        result["volatile"] = by_measure[measure]
    result["volatile_by_measure"] = by_measure
    result["votes"] = votes
    percentile = 100.0 * _better_share(item.value, list(item.history), "higher")
    result["peak"] = bool(result["volatile"]) and percentile >= rule["peak_percentile"]
    result["signal"].update(
        value=round(item.value, 6),
        history_cv=None if stats["cv"] is None else round(stats["cv"], 4),
        history_std_pp=round(stats["std_pp"], 6),
        history_mad_pp=round(stats["mad_pp"], 6),
        history_mean=round(stats["mean"], 6),
        history_percentile=round(percentile, 2),
        history_quarters=len(item.history),
        history_median=round(stats["median"], 6),
    )
    return result


def score_fa(
    income: pd.DataFrame | None,
    balance: pd.DataFrame | None,
    cashflow: pd.DataFrame | None,
    ratio: pd.DataFrame | None,
    sector: str,
    sector_metrics_config: dict[str, Any],
    requirements: dict[str, Any] | None = None,
    as_of: date | None = None,
    price_at=None,
) -> FAResult:
    """Single-stock FA (no peers): every indicator uses the small-group rule.

    Used where no cross-section exists (legacy backtest replay). The ranking path uses
    ``compute_fa_inputs`` + ``score_fa_group`` so banks are scored by sector percentile.
    """
    if sector not in sector_metrics_config.get("sector_sets", {}):
        return FAResult(None, "INSUFFICIENT_DATA", [f"No sector config for '{sector}'"], {})
    if (income is None or income.empty) and (balance is None or balance.empty):
        return FAResult(None, "INSUFFICIENT_DATA", ["No financial statements available"], {})
    statements = {"income": income, "balance": balance, "cashflow": cashflow, "ratio": ratio}
    inputs = compute_fa_inputs(
        statements, sector, sector_metrics_config, requirements, as_of, price_at
    )
    return score_fa_group({"_": inputs}, {"_": sector}, sector_metrics_config, as_of)["_"]
