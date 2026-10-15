import logging
import threading
from collections import Counter

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.models import CompanyDocument, ExtractionStatus
from app.repositories import InsightRepository
from app.schemas import StandardResponse
from app.schemas.document import DocumentItem, DocumentsResponse, FinancialAnalysis, FinancialExtraction, DocumentAnalysisError
from app.services.analysis_service import StockAnalysisService, StockNotFoundError
from app.services.document_client import Category
from app.services.document_service import MINABLE, DocumentService, document_summary
from app.services.document_quality import for_response
from app.services.statement_sources import figures_for

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/stocks", tags=["documents"])

CATEGORY_LABELS = {
    Category.FINANCIAL_STATEMENT: "Báo cáo tài chính",
    Category.ANNUAL_REPORT: "Báo cáo thường niên",
    Category.RESOLUTION_AGM: "Nghị quyết ĐHĐCĐ",
    Category.RESOLUTION_BOD: "Nghị quyết HĐQT",
    Category.GOVERNANCE_REPORT: "Báo cáo quản trị",
    Category.CHARTER: "Điều lệ",
    Category.PROSPECTUS: "Bản cáo bạch",
    Category.OTHER: "Khác",
}
# OCR chiếm nhiều CPU/RAM: mỗi lúc chỉ bóc tách một tài liệu theo yêu cầu
_mining_lock = threading.Lock()


def _fallback(db: Session | None, stock, doc: CompanyDocument):
    """(period_basis, template) -> bảng KQKD từ VCI / KBS khi số OCR không đạt; None nếu không tra được DB."""
    if db is None or stock is None:
        return None
    return lambda basis, template: figures_for(db, stock, doc, basis, template)


def _item(doc: CompanyDocument, db: Session | None = None, stock=None) -> DocumentItem:
    return DocumentItem(
        id=doc.id, category=doc.category, category_label=CATEGORY_LABELS.get(doc.category, doc.category),
        title=doc.title, url=doc.url, period=doc.period, year=doc.year, quarter=doc.quarter,
        consolidated=doc.consolidated, assurance=doc.assurance, published_on=doc.published_on,
        status=doc.status.value if doc.status else None, error_message=doc.error_message,
        summary=document_summary(doc, _fallback(db, stock, doc)),
    )


@router.get("/{ticker}/documents", response_model=StandardResponse[DocumentsResponse])
def documents(
    ticker: str,
    category: str | None = Query(None, description="FINANCIAL_STATEMENT, ANNUAL_REPORT, RESOLUTION_BOD..."),
    db: Session = Depends(get_db),
) -> StandardResponse[DocumentsResponse]:
    """Kho tài liệu PDF của doanh nghiệp (BCTC, BCTN, nghị quyết, báo cáo quản trị, điều lệ...) và các BCTC đã
    bóc tách: ý kiến kiểm toán, KQKD đọc từ PDF, kiểm tra đẳng thức và đối chiếu với dữ liệu VCI."""
    try:
        stock = StockAnalysisService(db).get_stock(ticker)
    except StockNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "STOCK_NOT_FOUND", "message": str(exc)}) from exc
    docs = InsightRepository(db).list_documents(stock.id)
    counts = Counter(CATEGORY_LABELS.get(d.category, d.category) for d in docs)
    items = [d for d in docs if category is None or d.category == category]
    analyses, errors = [], []
    for d in docs:
        if d.category != Category.FINANCIAL_STATEMENT or not d.extracted_data or "audit" not in d.extracted_data:
            continue
        try:
            # Kết quả sai cấu trúc vẫn hiển thị: giữ ý kiến kiểm toán, số KQKD lấy từ nguồn khác (VCI / KBS)
            analyses.append(FinancialAnalysis(document=_item(d, db, stock), **for_response(d.extracted_data, _fallback(db, stock, d))))
        except (ValidationError, TypeError, ValueError, KeyError, AttributeError):
            logger.exception("Kết quả tài liệu %s không hiển thị được, giữ các tài liệu khác trong phản hồi", d.id)
            errors.append(DocumentAnalysisError(document_id=d.id, title=d.title,
                          message="Kết quả cũ thiếu thông tin bảng/đơn vị; cần phân tích lại từ PDF gốc"))
    return StandardResponse(
        data=DocumentsResponse(ticker=stock.ticker, counts=dict(counts), items=[_item(d, db, stock) for d in items], analyses=analyses,
                               analysis_errors=errors),
        message=f"{len(items)} tài liệu, {len(analyses)} BCTC đã bóc tách",
    )


def _mine_background(document_id: int, claim_token: str) -> None:
    try:
        with SessionLocal() as db:
            DocumentService(db).mine_document(document_id, claim_token=claim_token)
    except Exception:
        logger.exception("Bóc tách tài liệu %s thất bại", document_id)
    finally:
        _mining_lock.release()


@router.post(
    "/{ticker}/documents/{document_id}/mine",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=StandardResponse[None],
)
def mine_document(ticker: str, document_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Tải và bóc tách một BCTC / BCTN bất kỳ trong kho tài liệu (chạy nền, 1-4 phút do OCR)."""
    try:
        stock = StockAnalysisService(db).get_stock(ticker)
    except StockNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "STOCK_NOT_FOUND", "message": str(exc)}) from exc
    doc = InsightRepository(db).get_document(document_id)
    if doc is None or doc.stock_id != stock.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không có tài liệu này")
    if doc.category not in MINABLE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Chỉ bóc tách được Báo cáo tài chính và Báo cáo thường niên")
    if not _mining_lock.acquire(blocking=False):
        raise HTTPException(status.HTTP_409_CONFLICT, "Đang bóc tách một tài liệu khác, thử lại sau ít phút")
    try:
        service = DocumentService(db)
        if not service._claim(document_id, allow_completed=True):
            raise HTTPException(status.HTTP_409_CONFLICT, "Tài liệu này đang được tác vụ khác xử lý")
        background.add_task(_mine_background, document_id, service.claim_token(document_id))
    except Exception:
        _mining_lock.release()
        raise
    return StandardResponse(message=f"Đang bóc tách '{doc.title}'; PDF scan có thể cần nhiều phút")
