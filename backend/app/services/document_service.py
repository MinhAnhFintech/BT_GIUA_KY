"""Kho tài liệu PDF của doanh nghiệp: đồng bộ danh mục (CafeF) và bóc tách các tài liệu quan trọng.

Mỗi mã có hàng trăm PDF (FPT: 198 BCTC từ 2005, 19 BCTN, 115 nghị quyết...). Toàn bộ được lưu DANH MỤC (link, kỳ,
loại, kiểm toán...). Chỉ tải và bóc tách các tài liệu có giá trị phân tích nhất, mặc định mỗi mã:
    - BCTC năm gần nhất đã kiểm toán (ưu tiên hợp nhất): ý kiến kiểm toán + KQKD + đối chiếu VCI
    - BCTC quý gần nhất (ưu tiên hợp nhất): KQKD + đối chiếu VCI
    - Báo cáo thường niên gần nhất: tầm nhìn, rủi ro, kế hoạch, chủ đề (annual_report_miner)
Tài liệu bất kỳ khác có thể bóc tách theo yêu cầu qua API.
"""

import logging
import time
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CompanyDocument, ExtractionStatus, FinancialRatio, Stock
from app.repositories import InsightRepository, StockRepository
from app.services import annual_report_miner, financial_report_miner
from app.services import document_client as dc
from app.services.sync_service import SyncReport
from app.schemas.document import FinancialExtraction
from app.services.document_quality import assess, prefer_candidate, usable, version_tuple

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
MINABLE = {dc.Category.FINANCIAL_STATEMENT, dc.Category.ANNUAL_REPORT}
NOT_SUMMABLE = ("eps_basic_vnd", "eps_diluted_vnd")
# BCTN scan dài nhất ~1,5 giờ OCR; quá 6 giờ vẫn PROCESSING coi như máy kia đã dừng giữa chừng
CLAIM_TIMEOUT_HOURS = 6


def save_attempt(document_id: int, previous: dict | None, candidate: dict | None, outcome: str) -> None:
    """Archive before every publication or rejected retry; no secrets/configuration are logged."""
    folder = BACKEND_DIR / "logs" / "document_attempts" / str(document_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{uuid4().hex}.json"
    path.write_text(json.dumps({"previous": previous, "candidate": candidate, "outcome": outcome},
                               ensure_ascii=False, default=str), encoding="utf-8")


class DocumentBusyError(RuntimeError):
    pass


class DocumentService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = InsightRepository(db)
        self.stocks = StockRepository(db)
        self._claims: dict[int, str] = {}

    # ================================================================ Danh mục

    def sync_catalog(self, tickers: list[str] | None = None) -> SyncReport:
        report = SyncReport(job="documents")
        started = time.monotonic()
        tickers = tickers or self.stocks.get_tracked_tickers()
        for ticker in tickers:
            try:
                stock = self._stock(ticker)
                items = dc.fetch_catalog(ticker)
                rows = [
                    {
                        "category": i.category, "title": i.title[:500], "url": i.url[:1000], "period": i.period,
                        "year": i.year, "quarter": i.quarter, "consolidated": i.consolidated,
                        "assurance": i.assurance, "published_on": i.published_on,
                    }
                    for i in items
                ]
                report.rows += self.repo.upsert_documents(stock.id, rows)
                self.db.commit()
                report.processed += 1
                logger.info("%s: %d tài liệu trong danh mục", ticker, len(rows))
            except Exception as exc:
                self.db.rollback()
                report.failed[ticker] = str(exc)
                logger.exception("Danh mục tài liệu %s thất bại", ticker)
        report.duration_s = time.monotonic() - started
        return report

    # ================================================================ Chọn tài liệu để bóc tách

    def select_targets(self, stock_id: int) -> list[CompanyDocument]:
        docs = self.repo.list_documents(stock_id)

        def best(candidates: list[CompanyDocument]) -> CompanyDocument | None:
            # Hợp nhất > không ghi (công ty không có con) > công ty mẹ, rồi mới đến kỳ mới nhất: dữ liệu VCI để đối
            # chiếu là số hợp nhất (vd VPL có BCTC công ty mẹ năm 2026 nhưng hợp nhất mới nhất là 2025)
            rank = {True: 2, None: 1, False: 0}
            assurance_rank = {"AUDITED": 2, "REVIEWED": 1, None: 0}
            return max(
                candidates,
                key=lambda d: (rank[d.consolidated], d.year or 0, d.quarter or 0, assurance_rank.get(d.assurance, 0)),
                default=None,
            )

        fs = [d for d in docs if d.category == dc.Category.FINANCIAL_STATEMENT and d.year]
        targets = [
            best([d for d in fs if d.quarter == 0 and d.assurance == "AUDITED"]),
            best([d for d in fs if d.quarter in (1, 2, 3, 4) and d.assurance in (None, "REVIEWED")]),
            best([d for d in docs if d.category == dc.Category.ANNUAL_REPORT and d.year]),
        ]
        return [t for t in targets if t is not None]

    def mine_targets(self, tickers: list[str] | None = None, force: bool = False) -> SyncReport:
        report = SyncReport(job="document_mining")
        started = time.monotonic()
        tickers = tickers or self.stocks.get_tracked_tickers()
        for ticker in tickers:
            stock = self.stocks.get_by_ticker(ticker)
            if stock is None:
                continue
            for doc in self.select_targets(stock.id):
                if not force and doc.status == ExtractionStatus.COMPLETED and self._is_current(doc):
                    continue
                try:
                    self.mine_document(doc.id, force_ocr=force)
                    report.rows += 1
                except DocumentBusyError:
                    logger.info("%s: '%s' đang được máy khác bóc tách, bỏ qua", ticker, doc.title)
                except Exception as exc:
                    report.failed[f"{ticker} {doc.title}"] = str(exc)[:300]
            report.processed += 1
        report.duration_s = time.monotonic() - started
        logger.info("Bóc tách tài liệu xong: %d mã, %d tài liệu, lỗi=%d (%.0fs)",
                    report.processed, report.rows, len(report.failed), report.duration_s)
        return report

    def _claim(self, document_id: int, allow_completed: bool) -> bool:
        """Nhận việc nguyên tử khi nhiều máy dùng chung DB: chỉ một máy đổi được trạng thái sang PROCESSING.

        Việc PROCESSING/PENDING quá CLAIM_TIMEOUT (máy kia bị tắt giữa chừng) được nhận lại.
        """
        from sqlalchemy import text

        token = uuid4().hex
        row = self.db.execute(
            text(
                """
                UPDATE company_documents
                SET status = 'PROCESSING', error_message = NULL, updated_at = now(),
                    extracted_data = COALESCE(extracted_data, '{}'::jsonb) || jsonb_build_object('_mining_claim', CAST(:token AS text))
                WHERE id = :id AND (
                    status IS NULL OR status = 'FAILED'
                    OR (:allow_completed AND status = 'COMPLETED')
                    OR (status IN ('PROCESSING', 'PENDING') AND updated_at < now() - make_interval(hours => :hours))
                )
                RETURNING id
                """
            ),
            {"id": document_id, "allow_completed": allow_completed, "hours": CLAIM_TIMEOUT_HOURS, "token": token},
        ).first()
        self.db.commit()
        if row is not None:
            self._claims[document_id] = token
        return row is not None

    def claim_token(self, document_id: int) -> str:
        return self._claims[document_id]

    def _lock_owned(self, document_id: int, token: str) -> CompanyDocument:
        doc = self.db.scalars(select(CompanyDocument).where(CompanyDocument.id == document_id)
                              .with_for_update().execution_options(populate_existing=True)).one()
        if (doc.extracted_data or {}).get("_mining_claim") != token:
            self.db.rollback()
            raise DocumentBusyError("Tài liệu đã được tác vụ khác nhận lại; không ghi đè kết quả")
        return doc

    @staticmethod
    def _is_current(doc: CompanyDocument) -> bool:
        # Kết quả từ miner mới hơn (máy khác) cũng là "hiện hành": không chạy lại bằng miner cũ hơn
        version = version_tuple((doc.extracted_data or {}).get("miner_version"))
        if doc.category == dc.Category.FINANCIAL_STATEMENT:
            return (version >= version_tuple(financial_report_miner.MINER_VERSION) and
                    not assess(doc.extracted_data)["needs_review"])
        return version >= version_tuple(annual_report_miner.MINER_VERSION)

    # ================================================================ Bóc tách 1 tài liệu

    def mine_document(self, document_id: int, *, claim_token: str | None = None, force_ocr: bool = False) -> CompanyDocument:
        doc = self.repo.get_document(document_id)
        if doc is None:
            raise LookupError(f"Không có tài liệu {document_id}")
        if doc.category not in MINABLE:
            raise ValueError("Chỉ bóc tách được Báo cáo tài chính và Báo cáo thường niên")
        if claim_token is None:
            if not self._claim(document_id, allow_completed=True):
                raise DocumentBusyError("Tài liệu đang được tác vụ khác xử lý")
            claim_token = self.claim_token(document_id)
        self.db.refresh(doc)  # _claim uses raw SQL; expire_on_commit=False would retain stale ORM state
        if (doc.extracted_data or {}).get("_mining_claim") != claim_token:
            raise DocumentBusyError("Không còn quyền xử lý tài liệu này")
        previous = deepcopy(doc.extracted_data or {})
        previous.pop("_mining_claim", None)
        stock = self.db.get(Stock, doc.stock_id)
        candidate = None
        try:
            label = doc.period or (doc.published_on.isoformat() if doc.published_on else str(doc.id))
            target = BACKEND_DIR / settings.DOCUMENT_DIR / stock.ticker / f"{doc.category}_{label.replace('/', '_')}_{doc.id}.pdf"
            pdf = dc.download(doc.url, target)
            logger.info("%s: bóc tách %s", stock.ticker, doc.title)
            if doc.category == dc.Category.FINANCIAL_STATEMENT:
                notes: list[str] = []

                def reference_for(period_basis: str) -> dict[str, float] | None:
                    reference, note = self._reference(stock.id, doc, period_basis=period_basis)
                    notes.append(note)
                    return reference

                data = financial_report_miner.mine_financial_statement(
                    pdf, doc.assurance, reference=reference_for, company_type=stock.company_type,
                    cache_dir=None if force_ocr else BACKEND_DIR / settings.DOCUMENT_DIR / "_ocr_cache",
                    force_ocr=force_ocr,
                )
                candidate = data
                data["reference_note"] = notes[-1] if notes else None
                FinancialExtraction.model_validate(data)
                data["quality"] = assess(data)
                if not usable(data) or not data["quality"]["unit_confirmed"]:
                    raise ValueError("Chưa đọc được KQKD hoặc chưa xác minh đơn vị tiền tệ; giữ kết quả trước để kiểm tra")
                save_attempt(document_id, previous, data, "candidate")
                doc = self._lock_owned(document_id, claim_token)
                if previous and not prefer_candidate(previous, data):
                    data = previous
                    doc.error_message = "Lần đọc mới chưa tốt hơn; giữ kết quả trước, xem cảnh báo và PDF gốc"
            else:
                data = annual_report_miner.mine(pdf, doc.year)
                candidate = data
                if not any(data.get(k) for k in ("vision", "risks", "revenue_plan", "themes")):
                    raise ValueError("Chưa đọc được nội dung BCTN; giữ kết quả trước")
                save_attempt(document_id, previous, data, "candidate")
                doc = self._lock_owned(document_id, claim_token)
                self.repo.upsert_annual_report(
                    stock.id, doc.year, source_url=doc.url, file_path=str(pdf),
                    status=ExtractionStatus.COMPLETED, extracted_data=data, error_message=None,
                )
            doc.extracted_data = data
            doc.file_path = str(pdf)
            doc.status = ExtractionStatus.COMPLETED
            self.db.commit()
            return doc
        except Exception as exc:
            self.db.rollback()
            save_attempt(document_id, previous, candidate, f"rejected:{type(exc).__name__}")
            doc = self._lock_owned(document_id, claim_token)
            doc.extracted_data = previous or None
            has_previous = usable(previous) if doc.category == dc.Category.FINANCIAL_STATEMENT else bool(previous)
            doc.status = ExtractionStatus.COMPLETED if has_previous else ExtractionStatus.FAILED
            doc.error_message = str(exc)[:2000]
            self.db.commit()
            logger.exception("Bóc tách tài liệu %s thất bại", document_id)
            raise

    def _reference(self, stock_id: int, doc: CompanyDocument, *, period_basis: str = "UNKNOWN") -> tuple[dict[str, float] | None, str]:
        """Số liệu VCI cùng kỳ để đối chiếu (VCI lưu số HỢP NHẤT theo quý / năm)."""
        if doc.consolidated is False:
            return None, "BCTC công ty mẹ: không đối chiếu (dữ liệu hệ thống là số hợp nhất)"

        def statement(quarter: int) -> dict[str, float] | None:
            row = self.db.scalars(
                select(FinancialRatio).where(
                    FinancialRatio.stock_id == stock_id, FinancialRatio.year == doc.year, FinancialRatio.quarter == quarter
                )
            ).first()
            return ((row.raw_data or {}).get("statements") or {}).get("income_statement") if row else None

        # Chỉ chọn số tham chiếu khi đã biết kỳ thật của cột đọc được: BCTC Q2 soát xét có thể in riêng quý 2
        # (bố cục 4 cột) hoặc chỉ lũy kế 6 tháng
        reviewed_q2 = doc.quarter == 2 and doc.assurance == "REVIEWED"
        half_year = doc.quarter == 6 or (doc.quarter == 2 and period_basis == "CUMULATIVE")
        if reviewed_q2 and period_basis == "UNKNOWN":
            return None, "Chưa xác định cột là số quý 2 hay lũy kế 6 tháng; không đối chiếu VCI"
        if doc.quarter in (3, 4) and period_basis == "CUMULATIVE":
            return None, "Cột đọc được là số lũy kế, VCI lưu số riêng từng quý; không đối chiếu"
        if half_year:
            q1, q2 = statement(1), statement(2)
            if not (q1 and q2):
                return None, "Chưa có số liệu Q1 + Q2 để đối chiếu báo cáo bán niên"
            summed = {k: q1[k] + q2[k] for k in set(q1) & set(q2)
                      if k not in NOT_SUMMABLE and q1[k] is not None and q2[k] is not None}
            return summed, "Đối chiếu với tổng Q1 + Q2 của dữ liệu hệ thống (VCI)"
        ref = statement(doc.quarter or 0)
        period = "năm" if not doc.quarter else f"quý {doc.quarter}"
        return ref, (f"Đối chiếu với số {period} {doc.year} của dữ liệu hệ thống (VCI)" if ref else
                     f"Hệ thống chưa có số liệu {period} {doc.year} (VCI chỉ giữ 8 kỳ gần nhất)")

    def _stock(self, ticker: str) -> Stock:
        stock = self.stocks.get_by_ticker(ticker)
        if stock is None:
            raise ValueError(f"Mã {ticker} chưa có trong bảng stocks")
        return stock


# ====================================================================== Chia việc giữa nhiều máy

EXPORT_VERSION = 1


def export_results(db: Session, tickers: list[str] | None = None) -> dict[str, Any]:
    """Kết quả đã bóc tách (để chia việc OCR cho nhiều máy rồi gộp về một DB).

    Ghép theo (mã, link PDF) / (mã, năm) chứ không theo id: id trong DB mỗi máy khác nhau.
    """
    from app.models import AnnualReport

    stmt = (
        select(CompanyDocument, Stock.ticker)
        .join(Stock, Stock.id == CompanyDocument.stock_id)
        .where(CompanyDocument.status == ExtractionStatus.COMPLETED)
    )
    if tickers:
        stmt = stmt.where(Stock.ticker.in_(tickers))
    documents = [
        {
            "ticker": ticker, "url": d.url, "category": d.category, "title": d.title, "period": d.period,
            "year": d.year, "quarter": d.quarter, "consolidated": d.consolidated, "assurance": d.assurance,
            "published_on": d.published_on.isoformat() if d.published_on else None, "extracted_data": d.extracted_data,
        }
        for d, ticker in db.execute(stmt)
    ]
    stmt = (
        select(AnnualReport, Stock.ticker)
        .join(Stock, Stock.id == AnnualReport.stock_id)
        .where(AnnualReport.status == ExtractionStatus.COMPLETED)
    )
    if tickers:
        stmt = stmt.where(Stock.ticker.in_(tickers))
    annual = [
        {"ticker": ticker, "year": r.year, "source_url": r.source_url, "extracted_data": r.extracted_data}
        for r, ticker in db.execute(stmt)
    ]
    return {"version": EXPORT_VERSION, "documents": documents, "annual_reports": annual}


def import_results(db: Session, payload: dict[str, Any]) -> dict[str, int]:
    """Gộp kết quả từ máy khác. Ghi đè tài liệu trùng (mã, link); bỏ qua mã chưa có trong bảng stocks."""
    from datetime import date
    from pydantic import ValidationError

    repo = InsightRepository(db)
    stocks = StockRepository(db)
    counts = {"documents": 0, "annual_reports": 0, "skipped_tickers": 0, "skipped_results": 0}
    if payload.get("version") != EXPORT_VERSION:
        raise ValueError("Phiên bản file kết quả không được hỗ trợ")
    cache: dict[str, Stock | None] = {}

    def stock_of(ticker: str) -> Stock | None:
        if ticker not in cache:
            cache[ticker] = stocks.get_by_ticker(ticker)
        return cache[ticker]

    for item in payload.get("documents", []):
        stock = stock_of(item["ticker"])
        if stock is None:
            counts["skipped_tickers"] += 1
            continue
        data = item.get("extracted_data")
        if item.get("category") not in MINABLE or not isinstance(data, dict):
            counts["skipped_results"] += 1
            continue
        if item["category"] == dc.Category.FINANCIAL_STATEMENT:
            try:
                FinancialExtraction.model_validate(data)
            except (ValidationError, TypeError):
                counts["skipped_results"] += 1
                continue
            if not usable(data) or not assess(data)["unit_confirmed"]:
                counts["skipped_results"] += 1
                continue
        elif not any(data.get(k) for k in ("vision", "risks", "revenue_plan", "themes")):
            counts["skipped_results"] += 1
            continue
        meta = {k: item[k] for k in ("category", "title", "period", "year", "quarter", "consolidated", "assurance")}
        meta["published_on"] = date.fromisoformat(item["published_on"]) if item.get("published_on") else None
        repo.upsert_documents(stock.id, [{**meta, "url": item["url"]}])
        doc = db.scalars(
            select(CompanyDocument).where(CompanyDocument.stock_id == stock.id, CompanyDocument.url == item["url"])
        ).one()
        # Row lock serializes import with an OCR publication; never overwrite an active claim.
        doc = db.scalars(select(CompanyDocument).where(CompanyDocument.id == doc.id)
                         .with_for_update().execution_options(populate_existing=True)).one()
        previous = deepcopy(doc.extracted_data)
        if doc.status in (ExtractionStatus.PROCESSING, ExtractionStatus.PENDING):
            counts["skipped_results"] += 1
            continue
        if doc.category == dc.Category.ANNUAL_REPORT and previous:
            counts["skipped_results"] += 1
            continue
        if doc.category == dc.Category.FINANCIAL_STATEMENT and previous and not prefer_candidate(previous, data):
            counts["skipped_results"] += 1
            continue
        save_attempt(doc.id, previous, data, "import")
        doc.extracted_data, doc.status, doc.error_message = deepcopy(data), ExtractionStatus.COMPLETED, None
        counts["documents"] += 1
    for item in payload.get("annual_reports", []):
        stock = stock_of(item["ticker"])
        if stock is None:
            continue
        # Never overwrite a completed annual result through this legacy import path.
        existing = repo.get_annual_report(stock.id, item["year"])
        if existing and existing.extracted_data:
            counts["skipped_results"] += 1
            continue
        data = item.get("extracted_data")
        if not isinstance(data, dict) or not any(data.get(k) for k in ("vision", "risks", "revenue_plan", "themes")):
            counts["skipped_results"] += 1
            continue
        repo.upsert_annual_report(
            stock.id, item["year"], source_url=item["source_url"], status=ExtractionStatus.COMPLETED,
            extracted_data=item["extracted_data"], error_message=None,
        )
        counts["annual_reports"] += 1
    db.commit()
    return counts


def document_summary(doc: CompanyDocument, reference_for=None, *, view: dict | None = None) -> dict[str, Any] | None:
    """Tóm tắt kết quả bóc tách để hiển thị trong danh sách tài liệu.

    reference_for(period_basis) -> số VCI cùng kỳ; dùng thay số OCR chưa đạt kiểm tra (xem for_response)."""
    data = doc.extracted_data or {}
    if doc.category == dc.Category.FINANCIAL_STATEMENT and data:
        from pydantic import ValidationError
        from app.schemas.document import FinancialExtraction
        from app.services.document_quality import for_response
        try:
            data = view if view is not None else for_response(data, reference_for, consolidated=doc.consolidated,
                                                             quarter=doc.quarter, assurance=doc.assurance)
        except (ValidationError, TypeError, ValueError, KeyError, AttributeError):
            return {"needs_review": True, "checks_ok": 0, "checks_total": 0}
        income = data.get("income_statement") or {}
        lines = {l["key"]: l for l in income.get("lines", [])}
        recon = income.get("reconciliation", [])
        return {
            "needs_review": data["quality"]["needs_review"],
            "figures_source": data.get("figures_source"),
            "opinion": (data.get("audit") or {}).get("opinion"),
            "auditor": (data.get("audit") or {}).get("auditor"),
            "net_revenue": (lines.get("net_sales") or lines.get("total_operating_income") or lines.get("operating_sales") or {}).get("current"),
            "net_profit": (lines.get("net_profit_loss_after_tax") or {}).get("current"),
            "checks_ok": sum(c["ok"] for c in income.get("checks", [])),
            "checks_total": len(income.get("checks", [])),
            "matched": sum(r["match"] for r in recon),
            "compared": len(recon),
        }
    if doc.category == dc.Category.ANNUAL_REPORT and data:
        return {"risks": len(data.get("risks", [])), "themes": len(data.get("themes", []))}
    return None
