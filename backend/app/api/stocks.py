from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.repositories import FinancialRepository, StockRepository
from app.schemas import ChartDataResponse, DashboardResponse, StandardResponse, StockSearchItem
from app.services.analysis_service import NoPriceDataError, StockAnalysisService, StockNotFoundError

router = APIRouter(prefix="/stocks", tags=["stocks"])

FINANCIAL_FIELDS = (
    "pe", "pb", "ps", "ev_ebitda", "eps", "bvps", "market_cap", "dividend_yield", "roe", "roa",
    "gross_margin", "net_margin", "asset_turnover", "debt_to_equity", "current_ratio", "quick_ratio",
    "revenue", "gross_profit", "net_income", "operating_cash_flow", "total_assets", "equity",
)


def _not_found(exc: LookupError) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("/search", response_model=StandardResponse[list[StockSearchItem]])
def search_stocks(
    q: str = Query(..., min_length=1, max_length=50, description="Mã hoặc tên công ty (gõ không dấu được)"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> StandardResponse[list[StockSearchItem]]:
    results = StockRepository(db).search_by_ticker(q, limit)
    items = [
        StockSearchItem(
            ticker=s.ticker, company_name=s.company_name, short_name=s.short_name, exchange=s.exchange,
            industry=s.industry, is_vn30=s.is_vn30, has_data=has_data,
        )
        for s, has_data in results
    ]
    return StandardResponse(data=items, message=f"{len(items)} kết quả")


@router.get("/{ticker}/history", response_model=StandardResponse[ChartDataResponse])
def price_history(
    ticker: str,
    limit: int = Query(250, ge=1, le=2000, description="Số phiên gần nhất"),
    indicators: bool = Query(True, description="Kèm MA20/50/200, RSI14, MACD"),
    db: Session = Depends(get_db),
) -> StandardResponse[ChartDataResponse]:
    try:
        data = StockAnalysisService(db).chart(ticker, limit, indicators)
    except (StockNotFoundError, NoPriceDataError) as exc:
        raise _not_found(exc) from exc
    return StandardResponse(data=ChartDataResponse(**data))


@router.get("/{ticker}/dashboard", response_model=StandardResponse[DashboardResponse])
def dashboard(ticker: str, db: Session = Depends(get_db)) -> StandardResponse[DashboardResponse]:
    """Tổng hợp phân tích kỹ thuật + cơ bản + khuyến nghị MUA / NẮM GIỮ / BÁN."""
    try:
        data = StockAnalysisService(db).dashboard(ticker)
    except (StockNotFoundError, NoPriceDataError) as exc:
        raise _not_found(exc) from exc
    return StandardResponse(data=DashboardResponse(**data))


@router.get("/{ticker}/financials", response_model=StandardResponse[list[dict[str, Any]]])
def financials(
    ticker: str,
    period: str = Query("year", pattern="^(year|quarter)$"),
    db: Session = Depends(get_db),
) -> StandardResponse[list[dict[str, Any]]]:
    """Chuỗi chỉ số tài chính theo năm hoặc quý (đơn vị: tỷ đồng, %, lần)."""
    try:
        stock = StockAnalysisService(db).get_stock(ticker)
    except StockNotFoundError as exc:
        raise _not_found(exc) from exc
    rows = FinancialRepository(db).get_periods(stock.id, quarterly=period == "quarter")
    data = [
        {
            "year": r.year,
            "quarter": r.quarter,
            **{f: getattr(r, f) for f in FINANCIAL_FIELDS},
            "quality_warnings": (r.raw_data or {}).get("quality_warnings", []),
        }
        for r in rows
    ]
    return StandardResponse(data=data, message=f"{len(data)} kỳ")
