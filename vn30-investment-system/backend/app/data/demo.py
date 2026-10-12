"""SYNTHETIC offline providers for demos and end-to-end tests. Never real market data.

Tickers are fictitious (DMA, DMB, ...) so demo numbers cannot be mistaken for a listed
company. Output frames use the same schema as the VCI providers, so the whole pipeline
(storage, validation, scoring, PDF) runs unchanged. Everything is seeded and repeatable.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from backend.app.data.contracts import Provenance, ProviderBatch

SOURCE = "SYNTHETIC"
# 30 fictitious tickers (a demo VN30 basket must have 30 members); the sector mix is
# loosely shaped like VN30 so banking reaches the >= 5 peers of the percentile rule.
DEMO_SYMBOLS = {
    "DMA": "banking",
    "DMB": "banking",
    "DMC": "securities",
    "DMD": "technology",
    "DME": "retail",
    "DMF": "steel",
    "DMG": "consumer_staples",
    "DMH": "real_estate",
    **{f"DM{c}": "banking" for c in "IJKLMNOPQRS"},
    "DMT": "retail",
    "DMU": "consumer_staples",
    "DMV": "consumer_staples",
    "DMW": "real_estate",
    "DMX": "real_estate",
    "DMY": "oil_gas",
    "DMZ": "oil_gas",
    "DNA": "general",
    "DNB": "general",
    "DNC": "real_estate",
    "DND": "consumer_staples",
}
assert len(DEMO_SYMBOLS) == 30


def _rng(*parts) -> random.Random:
    return random.Random(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest())


def _provenance(kind: str, symbol: str, as_of: date, frame) -> Provenance:
    digest = hashlib.sha256(
        (kind + symbol + frame.to_json(orient="split", date_format="iso")).encode()
    ).hexdigest()
    return Provenance(
        f"{SOURCE}/demo", f"synthetic://{kind}/{symbol}", datetime.now(UTC), as_of, digest
    )


def _quarters(as_of: date, count: int) -> list[str]:
    """Quarter labels whose 45-day publication lag has passed at ``as_of``."""
    year, quarter = as_of.year, (as_of.month - 1) // 3 + 1
    labels = []
    while len(labels) < count:
        quarter -= 1
        if quarter == 0:
            year, quarter = year - 1, 4
        end = date(year, quarter * 3, 28)
        if (as_of - end).days >= 45:
            labels.append(f"{year}-Q{quarter}")
    return labels


class DemoPriceProvider:
    source = SOURCE

    def prices(self, symbol: str, start: date, end: date) -> ProviderBatch:
        rng = _rng("price", symbol)
        price, rows, day = 20 + rng.random() * 60, [], date(2021, 1, 4)
        drift = (rng.random() - 0.45) * 0.0015
        while day <= end:
            if day.weekday() < 5:
                change = drift + rng.gauss(0, 0.017)
                open_ = price
                price = max(1.0, price * (1 + change))
                high, low = max(open_, price) * 1.005, min(open_, price) * 0.995
                if day >= start:
                    rows.append(
                        dict(
                            time=day.isoformat(),
                            open=round(open_, 2),
                            high=round(high, 2),
                            low=round(low, 2),
                            close=round(price, 2),
                            volume=int(1_000_000 * (0.5 + rng.random())),
                        )
                    )
            day += timedelta(days=1)
        frame = pd.DataFrame(rows)
        return ProviderBatch(
            rows, _provenance("prices", symbol, end, frame), ("SYNTHETIC_DEMO_DATA",)
        )


class DemoFundamentalsProvider:
    source = SOURCE

    def _frame(self, symbol, period, rows):
        as_of = date.today()
        labels = (
            _quarters(as_of, 24)
            if period == "quarter"
            else [str(as_of.year - k) for k in range(1, 9)]
        )
        rng = _rng("fa", symbol, period)
        growth = 0.02 + rng.random() * 0.04
        data = []
        for item, item_id, base, unit, kind in rows:
            row = {"item": item, "item_en": item, "item_id": item_id, "unit": unit}
            for i, label in enumerate(labels):
                scale = (1 + growth) ** (-i) if kind == "flow" else 1.0
                noise = 1 + rng.gauss(0, 0.03)
                row[label] = (
                    round(base * scale * noise, 6) if kind != "ratio" else round(base * noise, 6)
                )
            data.append(row)
        return pd.DataFrame(data)

    def probe(self, symbol):
        frame = self.income_statement(symbol, "quarter")
        labels = sorted(c for c in frame.columns if "-Q" in str(c))
        digest = hashlib.sha256(frame.to_json(orient="split").encode()).hexdigest()
        return (labels[-1] if labels else None), digest

    def income_statement(self, symbol, period="quarter"):
        revenue = 10e12 * (0.5 + _rng("size", symbol).random())
        return self._frame(
            symbol,
            period,
            [
                ("Doanh thu thuần", "net_revenue", revenue, "VND", "flow"),
                ("Giá vốn hàng bán", "cogs", -0.78 * revenue, "VND", "flow"),
                ("Lãi/(lỗ) thuần sau thuế", "net_profit", 0.09 * revenue, "VND", "flow"),
                (
                    "Doanh thu nghiệp vụ môi giới chứng khoán",
                    "brokerage",
                    0.1 * revenue,
                    "VND",
                    "flow",
                ),
            ],
        )

    def balance_sheet(self, symbol, period="quarter"):
        assets = 60e12 * (0.5 + _rng("size", symbol).random())
        return self._frame(
            symbol,
            period,
            [
                ("TỔNG CỘNG TÀI SẢN", "total_assets", assets, "VND", "stock"),
                ("NỢ PHẢI TRẢ", "liabilities", 0.55 * assets, "VND", "stock"),
                ("Vốn chủ sở hữu", "equity", 0.45 * assets, "VND", "stock"),
                ("Hàng tồn kho", "inventory", 0.12 * assets, "VND", "stock"),
                ("Vay ngắn hạn", "st_debt", 0.15 * assets, "VND", "stock"),
                ("Vay dài hạn", "lt_debt", 0.10 * assets, "VND", "stock"),
                ("Các khoản cho vay", "margin", 0.3 * assets, "VND", "stock"),
            ],
        )

    def cash_flow(self, symbol, period="quarter"):
        revenue = 10e12 * (0.5 + _rng("size", symbol).random())
        return self._frame(
            symbol,
            period,
            [
                (
                    "Lưu chuyển tiền tệ ròng từ các hoạt động sản xuất kinh doanh",
                    "cfo",
                    0.1 * revenue,
                    "VND",
                    "flow",
                ),
                (
                    "Tiền chi để mua sắm, xây dựng TSCĐ và các tài sản dài hạn khác",
                    "capex",
                    -0.06 * revenue,
                    "VND",
                    "flow",
                ),
            ],
        )

    def ratio(self, symbol, period="quarter"):
        rng = _rng("ratio", symbol)
        return self._frame(
            symbol,
            period,
            [
                ("ROE (%)", "roe", 0.08 + rng.random() * 0.15, "ratio", "ratio"),
                ("ROA (%)", "roa", 0.01 + rng.random() * 0.05, "ratio", "ratio"),
                ("P/E", "pe_ratio", 8 + rng.random() * 10, "multiple", "ratio"),
                (
                    "Net Interest Margin",
                    "net_interest_margin",
                    0.025 + rng.random() * 0.02,
                    "ratio",
                    "ratio",
                ),
                ("NPL (%)", "npl", 0.008 + rng.random() * 0.02, "ratio", "ratio"),
                (
                    "Loan Loss Reserves/NPLs",
                    "loan_loss_reserves_to_npls",
                    -(0.8 + rng.random()),
                    "multiple",
                    "ratio",
                ),
                ("CIR", "cir", -(0.3 + rng.random() * 0.2), "ratio", "ratio"),
                ("CASA Ratio", "casa_ratio", 0.1 + rng.random() * 0.25, "ratio", "ratio"),
                ("EBITDA", "ebitda", 4e12 * (0.5 + rng.random()), "VND", "flow"),
            ],
        )


class DemoNewsProvider:
    source = SOURCE

    TEMPLATES = [
        "{s}: Kết quả kinh doanh quý tăng trưởng (SYNTHETIC)",
        "{s}: Nghị quyết HĐQT về kế hoạch năm (SYNTHETIC)",
        "{s}: Cổ đông lớn đăng ký bán cổ phiếu (SYNTHETIC)",
        "{s}: Khởi công dự án mở rộng nhà máy (SYNTHETIC)",
    ]

    def news(self, symbol, start=None, end=None) -> ProviderBatch:
        rng = _rng("news", symbol)
        end = end or datetime.now(UTC)
        count = rng.randint(0, 3)  # some symbols get no news -> exercises NO_NEWS
        rows = [
            dict(
                title=self.TEMPLATES[rng.randrange(len(self.TEMPLATES))].format(s=symbol),
                url=f"synthetic://news/{symbol}/{k}",
                published_at=(end - timedelta(days=math.floor(rng.random() * 25))).isoformat(),
            )
            for k in range(count)
        ]
        frame = pd.DataFrame(rows)
        warnings = ("SYNTHETIC_DEMO_DATA",) + (() if rows else ("NO_NEWS_IN_WINDOW",))
        return ProviderBatch(rows, _provenance("news", symbol, end.date(), frame), warnings)
