"""Ghép phân tích kỹ thuật + cơ bản thành dashboard và khuyến nghị đầu tư."""

import threading
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import FinancialRatio, Stock, StockPrice
from app.repositories import FinancialRepository, PriceRepository, StockRepository
from app.services.fundamental_service import FundamentalService
from app.services.technical_service import TechnicalService, prices_to_frame

FA_WEIGHT, TA_WEIGHT = 0.6, 0.4
BUY_THRESHOLD, SELL_THRESHOLD = 65, 40
MIN_LIQUIDITY_BN = 1.0  # giá trị giao dịch TB 20 phiên tối thiểu (tỷ đồng)
STALE_PRICE_DAYS = 5
DISCLAIMER = (
    "Khuyến nghị được tạo tự động từ mô hình định lượng trên dữ liệu công khai, chỉ mang tính tham khảo, "
    "không phải lời khuyên đầu tư. Nhà đầu tư tự chịu trách nhiệm với quyết định của mình."
)


_screener_cache: dict[tuple, list[dict[str, Any]]] = {}
_screener_lock = threading.Lock()


class StockNotFoundError(LookupError):
    pass


class NoPriceDataError(LookupError):
    pass


class StockAnalysisService:
    def __init__(self, db: Session):
        self.stocks = StockRepository(db)
        self.prices = PriceRepository(db)
        self.financials = FinancialRepository(db)
        self.technical = TechnicalService()
        self.fundamental = FundamentalService()

    # ------------------------------------------------------------ helpers

    def get_stock(self, ticker: str) -> Stock:
        stock = self.stocks.get_by_ticker(ticker)
        if stock is None:
            raise StockNotFoundError(f"Không tìm thấy mã {ticker.upper()}")
        return stock

    def price_frame(self, stock: Stock, limit: int | None = None) -> pd.DataFrame:
        rows = self.prices.get_historical_prices(stock.id, limit=limit)
        if not rows:
            raise NoPriceDataError(
                f"Chưa có dữ liệu giá cho {stock.ticker}. Gọi POST {settings.API_V1_PREFIX}/sync/stocks/{stock.ticker} để đồng bộ."
            )
        return prices_to_frame(rows)

    # ------------------------------------------------------------ chart

    def chart(self, ticker: str, limit: int, with_indicators: bool) -> dict[str, Any]:
        stock = self.get_stock(ticker)
        # Lấy dư 200 phiên để MA200 có giá trị ngay từ nến đầu tiên được trả về
        df = self.price_frame(stock, limit=limit + 200 if with_indicators else limit)
        if with_indicators:
            df = self.technical.indicators(df)
        df = df.iloc[-limit:]
        columns = [c for c in ("ma20", "ma50", "ma200", "rsi14", "macd", "macd_signal", "macd_hist") if c in df]
        df = df.astype(object).where(pd.notna(df), None)
        bars = [
            {
                "time": r["date"], "open": r["open"], "high": r["high"], "low": r["low"],
                "close": r["close"], "volume": int(r["volume"]),
                **{c: (round(float(r[c]), 3) if r[c] is not None else None) for c in columns},
            }
            for r in df.to_dict("records")
        ]
        return {"ticker": stock.ticker, "count": len(bars), "bars": bars}

    # ------------------------------------------------------------ screener

    def screener(self, tickers: list[str]) -> list[dict[str, Any]]:
        """Chạy dashboard cho cả nhóm, xếp hạng theo điểm tổng hợp giảm dần.

        Kết quả được cache tới khi có phiên giá hoặc BCTC mới (khoá = dữ liệu mới nhất trong DB).
        """
        db = self.stocks.db
        version = db.execute(
            select(func.max(StockPrice.trade_date), select(func.max(FinancialRatio.updated_at)).scalar_subquery())
        ).one()
        key = (tuple(tickers), version[0], version[1])
        with _screener_lock:
            if key in _screener_cache:
                return _screener_cache[key]

        items = []
        for ticker in tickers:
            try:
                d = self.dashboard(ticker)
            except LookupError:
                continue
            rec, fa, tech = d["recommendation"], d["fundamental"], d["technical"]
            val = fa["valuation"] or {}
            metric = val.get(val.get("primary_metric", ""), {}) if val else {}
            pio = fa["piotroski"]
            items.append({
                "ticker": d["stock"]["ticker"],
                "short_name": d["stock"]["short_name"],
                "industry": d["stock"]["industry"],
                "close": tech["price"]["close"],
                "change_pct": tech["price"]["change_pct"],
                "action": rec["action"],
                "score": rec["score"],
                "confidence": rec["confidence"],
                "fundamental_score": rec["fundamental_score"],
                "technical_score": rec["technical_score"],
                "trend": tech["trend"],
                "valuation_method": val.get("method"),
                "valuation_multiple": metric.get("current"),
                "valuation_percentile": metric.get("percentile"),
                "roe": (fa["ttm"] or {}).get("roe"),
                "piotroski": f"{pio['score']}/{pio['max_score']}" if pio else None,
                "upside_low_pct": (val.get("fair_value") or {}).get("upside_low_pct") if val else None,
            })
        items.sort(key=lambda i: i["score"], reverse=True)
        with _screener_lock:
            _screener_cache.clear()  # chỉ giữ phiên bản dữ liệu mới nhất
            _screener_cache[key] = items
        return items

    # ------------------------------------------------------------ dashboard

    def dashboard(self, ticker: str) -> dict[str, Any]:
        stock = self.get_stock(ticker)
        df = self.price_frame(stock)
        technical = self.technical.analyze(df)

        annual = self.financials.get_periods(stock.id, quarterly=False)
        quarterly = self.financials.get_periods(stock.id, quarterly=True)
        financial = self.fundamental.is_financial(stock, annual)
        shares = stock.listed_shares or next(
            (r.shares_outstanding for r in reversed([*annual, *quarterly]) if r.shares_outstanding), None
        )

        piotroski = self.fundamental.piotroski(annual, financial)
        ttm = self.fundamental.ttm_metrics(annual, quarterly)
        valuation = self.fundamental.valuation(df, annual, quarterly, shares, financial)
        fa_score = self.fundamental.score(piotroski, ttm, valuation)
        fa_rating = None
        if fa_score["score"] is not None:
            fa_rating = "TÍCH CỰC" if fa_score["score"] >= BUY_THRESHOLD else "TIÊU CỰC" if fa_score["score"] <= SELL_THRESHOLD else "TRUNG LẬP"

        return {
            "stock": {
                "ticker": stock.ticker,
                "company_name": stock.company_name,
                "short_name": stock.short_name,
                "exchange": stock.exchange,
                "industry": stock.industry,
                "company_type": stock.company_type,
                "is_vn30": stock.is_vn30,
                "listed_shares": stock.listed_shares,
            },
            "technical": technical,
            "fundamental": {
                "is_financial": financial,
                "piotroski": piotroski,
                "ttm": ttm or None,
                "valuation": valuation,
                "score": fa_score,
                "rating": fa_rating,
                "signals": self.fundamental.reasons(piotroski, ttm, valuation),
            },
            "recommendation": self._recommend(fa_score["score"], technical, valuation),
            "risks": self._risks(technical, ttm, financial),
            "data_quality": self._data_quality(technical["as_of"], annual, quarterly),
            "generated_at": datetime.now(ZoneInfo(settings.TIMEZONE)),
        }

    @staticmethod
    def _recommend(fa: int | None, technical: dict[str, Any], valuation: dict[str, Any] | None) -> dict[str, Any]:
        ta = technical["score"]
        total = round(fa * FA_WEIGHT + ta * TA_WEIGHT) if fa is not None else ta
        action = "MUA" if total >= BUY_THRESHOLD else "BÁN" if total <= SELL_THRESHOLD else "NẮM GIỮ"

        if fa is None:
            confidence = "THẤP"
        elif (fa >= 60 and ta >= 60) or (fa <= 40 and ta <= 40):
            confidence = "CAO"  # cơ bản và kỹ thuật cùng chiều
        else:
            confidence = "TRUNG BÌNH"

        fa_text = f"cơ bản {fa}/100" if fa is not None else "thiếu dữ liệu cơ bản"
        summary = (
            f"{action} - điểm tổng hợp {total}/100 ({fa_text}, kỹ thuật {ta}/100, "
            f"xu hướng {technical['trend'].lower()})."
        )
        fv = valuation.get("fair_value") if valuation else None
        if fv:
            summary += (
                f" Vùng giá tham chiếu theo {valuation['method']} lịch sử (P25 - trung vị): "  # type: ignore[index]
                f"{fv['low']:,.1f} - {fv['base']:,.1f} nghìn đồng "
                f"({fv['upside_low_pct']:+.1f}% đến {fv['upside_base_pct']:+.1f}%)."
            )
        return {
            "action": action,
            "score": total,
            "confidence": confidence,
            "fundamental_score": fa,
            "technical_score": ta,
            "summary": summary,
            "disclaimer": DISCLAIMER,
        }

    @staticmethod
    def _risks(technical: dict[str, Any], ttm: dict[str, Any], financial: bool) -> list[str]:
        risks: list[str] = []
        price = technical["price"]
        if price["avg_volume_20d"] and price["close"]:
            liquidity_bn = price["avg_volume_20d"] * price["close"] * 1000 / 1e9
            if liquidity_bn < MIN_LIQUIDITY_BN:
                risks.append(f"Thanh khoản thấp: giá trị giao dịch TB 20 phiên chỉ {liquidity_bn:.2f} tỷ đồng")
        vol = technical["risk"].get("volatility_1y_pct")
        if vol and vol > 50:
            risks.append(f"Biến động giá cao: {vol:.0f}%/năm")
        dd = technical["risk"].get("max_drawdown_1y_pct")
        if dd is not None and dd < -40:
            risks.append(f"Mức sụt giảm tối đa 1 năm {dd:.0f}%")
        if ttm.get("net_income") is not None and ttm["net_income"] <= 0:
            risks.append("Lợi nhuận 4 quý gần nhất âm")
        de = ttm.get("debt_to_equity")
        if not financial and de is not None and de > 2.5:
            risks.append(f"Đòn bẩy cao: Nợ/VCSH {de:.2f} lần")
        if ttm.get("revenue_growth_pct") is not None and ttm["revenue_growth_pct"] < -20:
            risks.append(f"Doanh thu suy giảm mạnh {ttm['revenue_growth_pct']:.0f}% so với cùng kỳ")
        return risks

    @staticmethod
    def _data_quality(
        price_as_of: date, annual: list[FinancialRatio], quarterly: list[FinancialRatio]
    ) -> dict[str, Any]:
        warnings: list[str] = []
        stale_days = (date.today() - price_as_of).days
        if stale_days > STALE_PRICE_DAYS:
            warnings.append(f"Giá cập nhật lần cuối {stale_days} ngày trước ({price_as_of})")
        for r in [*annual[-2:], *quarterly[-4:]]:
            label = f"Q{r.quarter}/{r.year}" if r.quarter else f"Năm {r.year}"
            for w in (r.raw_data or {}).get("quality_warnings", []):
                warnings.append(f"{label}: {w}")
        latest = quarterly[-1] if quarterly else annual[-1] if annual else None
        return {
            "price_as_of": price_as_of,
            "latest_financial_period": (f"Q{latest.quarter}/{latest.year}" if latest.quarter else f"Năm {latest.year}") if latest else None,
            "warnings": warnings,
        }
