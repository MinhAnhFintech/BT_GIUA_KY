from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Stock
from app.repositories import FinancialRepository, PriceRepository, StockRepository
from app.schemas import ChartDataResponse, DashboardResponse, StandardResponse, StockSearchItem
from app.schemas.insight import InsightsResponse
from app.schemas.stock import FinancialPeriod, ScreenerItem, StockQuote
from app.services.analysis_service import NoPriceDataError, StockAnalysisService, StockNotFoundError
from app.services.insight_service import InsightService

router = APIRouter(prefix="/stocks", tags=["stocks"])

ERROR_404 = {404: {"description": "detail = {code: STOCK_NOT_FOUND | NO_PRICE_DATA, message}"}}


def _not_found(exc: LookupError) -> HTTPException:
    code = "NO_PRICE_DATA" if isinstance(exc, NoPriceDataError) else "STOCK_NOT_FOUND"
    return HTTPException(status.HTTP_404_NOT_FOUND, {"code": code, "message": str(exc)})


def _group_tickers(db: Session, group: str) -> list[str]:
    if group.upper() != "VN30":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Hiện chỉ hỗ trợ nhóm VN30")
    return list(db.scalars(select(Stock.ticker).where(Stock.is_vn30.is_(True)).order_by(Stock.ticker)))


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


@router.get("/quotes", response_model=StandardResponse[list[StockQuote]])
def quotes(
    tickers: str | None = Query(None, description="Danh sách mã, phân tách bằng dấu phẩy (tối đa 50)"),
    group: str | None = Query(None, description="Hoặc lấy cả nhóm: VN30"),
    db: Session = Depends(get_db),
) -> StandardResponse[list[StockQuote]]:
    """Giá đóng cửa gần nhất và % thay đổi cho nhiều mã (watchlist, bảng giá)."""
    if group:
        wanted = _group_tickers(db, group)
    elif tickers:
        wanted = list(dict.fromkeys(t.strip().upper() for t in tickers.split(",") if t.strip()))[:50]
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Cần tham số tickers hoặc group")

    stocks = {s.ticker: s for s in StockRepository(db).get_by_tickers(wanted)}
    latest = PriceRepository(db).get_latest_quotes([s.id for s in stocks.values()])
    items = []
    for t in wanted:
        stock = stocks.get(t)
        points = latest.get(stock.id, []) if stock else []
        close = points[0][1] if points else None
        prev = points[1][1] if len(points) > 1 else None
        items.append(
            StockQuote(
                ticker=t,
                short_name=stock.short_name if stock else None,
                close=close,
                change=round(close - prev, 2) if close is not None and prev else None,
                change_pct=round((close / prev - 1) * 100, 2) if close is not None and prev else None,
                as_of=points[0][0] if points else None,
            )
        )
    return StandardResponse(data=items)


@router.get("/screener", response_model=StandardResponse[list[ScreenerItem]])
def screener(
    group: Literal["VN30"] = Query("VN30"),
    db: Session = Depends(get_db),
) -> StandardResponse[list[ScreenerItem]]:
    """Xếp hạng cơ hội đầu tư trong nhóm theo điểm tổng hợp (cache theo phiên giao dịch mới nhất)."""
    items = StockAnalysisService(db).screener(_group_tickers(db, group))
    return StandardResponse(data=[ScreenerItem(**i) for i in items], message=f"{len(items)} mã")


@router.get("/{ticker}/history", response_model=StandardResponse[ChartDataResponse], responses=ERROR_404)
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


@router.get("/{ticker}/dashboard", response_model=StandardResponse[DashboardResponse], responses=ERROR_404)
def dashboard(ticker: str, db: Session = Depends(get_db)) -> StandardResponse[DashboardResponse]:
    """Tổng hợp phân tích kỹ thuật + cơ bản + khuyến nghị MUA / NẮM GIỮ / BÁN."""
    try:
        data = StockAnalysisService(db).dashboard(ticker)
    except (StockNotFoundError, NoPriceDataError) as exc:
        raise _not_found(exc) from exc
    return StandardResponse(data=DashboardResponse(**data))


@router.get("/{ticker}/insights", response_model=StandardResponse[InsightsResponse], responses=ERROR_404)
def insights(
    ticker: str,
    days: int = Query(90, ge=7, le=365, description="Cửa sổ tin tức (ngày)"),
    db: Session = Depends(get_db),
) -> StandardResponse[InsightsResponse]:
    """AI Insights: sentiment tin tức (PhoBERT + luật), tin nổi bật, từ khoá, và Tầm nhìn / Rủi ro /
    Kế hoạch doanh thu bóc tách từ Báo cáo thường niên PDF."""
    try:
        data = InsightService(db).insights(ticker, days)
    except StockNotFoundError as exc:
        raise _not_found(exc) from exc
    return StandardResponse(data=InsightsResponse(**data), message=f"{data['sentiment']['count']} tin")


@router.get("/{ticker}/financials", response_model=StandardResponse[list[FinancialPeriod]], responses=ERROR_404)
def financials(
    ticker: str,
    period: Literal["year", "quarter"] = Query("year"),
    db: Session = Depends(get_db),
) -> StandardResponse[list[FinancialPeriod]]:
    """Chuỗi chỉ số tài chính theo năm hoặc quý (đơn vị: tỷ đồng, %, lần)."""
    try:
        stock = StockAnalysisService(db).get_stock(ticker)
    except StockNotFoundError as exc:
        raise _not_found(exc) from exc
    rows = FinancialRepository(db).get_periods(stock.id, quarterly=period == "quarter")
    data = [
        FinancialPeriod.model_validate(r, from_attributes=True).model_copy(
            update={"quality_warnings": (r.raw_data or {}).get("quality_warnings", [])}
        )
        for r in rows
    ]
    return StandardResponse(data=data, message=f"{len(data)} kỳ")
