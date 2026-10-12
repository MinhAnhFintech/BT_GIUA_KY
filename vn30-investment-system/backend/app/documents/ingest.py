"""Store a PDF (Zenodo or upload), extract text per page, optional OCR, index for FTS5.

Text extraction uses the PDF's own text layer (pypdf). A page without a usable text layer
(scanned) is OCR'd only when Tesseract (with the configured language) and PyMuPDF are
installed; otherwise it stays empty with method ``none`` and the document is flagged, so the
UI says "chưa trích xuất" instead of pretending the page has no content.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import shutil
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import PROJECT_ROOT
from backend.app.db.models import Document, DocumentPage
from backend.app.documents import DocumentError, storage_dir

logger = logging.getLogger(__name__)


GLYPH_UNI = re.compile(r"/uni((?:[0-9A-Fa-f]{4})+)")
GLYPH_U = re.compile(r"/u([0-9A-Fa-f]{4,6})(?![0-9A-Za-z])")


def decode_glyph_names(text: str) -> str:
    """Glyph names pypdf emits for fonts without a ToUnicode map ("/uni1EEF" -> "ữ").

    Adobe Glyph List convention: ``uniXXXX[YYYY…]`` is a sequence of BMP code points and
    ``uXXXX[XX]`` one code point. Found on real VN annual reports (12/10/2026: 53,920 names
    in one 233-page report); decoded text matched PyMuPDF's on 98% of words per page.
    """

    def uni(match: re.Match) -> str:
        hexes = match.group(1)
        return "".join(chr(int(hexes[i : i + 4], 16)) for i in range(0, len(hexes), 4))

    text = GLYPH_UNI.sub(uni, text)
    return GLYPH_U.sub(lambda m: chr(int(m.group(1), 16)), text)


def clean_text(text: str) -> str:
    """Glyph names decoded, NFC, no control characters, single spaces, one blank line max."""
    text = unicodedata.normalize("NFC", decode_glyph_names(text or ""))
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def ocr_available(cfg: dict[str, Any]) -> tuple[bool, str]:
    """(usable, reason). Optional dependency: never required for the rest of the system."""
    if not cfg["ocr"]["enabled"]:
        return False, "OCR tắt trong config"
    if shutil.which("tesseract") is None:
        return False, "Chưa cài Tesseract OCR"
    try:
        import pymupdf  # noqa: F401
        import pytesseract

        languages = pytesseract.get_languages(config="")
    except Exception as exc:  # noqa: BLE001
        return False, f"Thiếu thư viện OCR ({type(exc).__name__})"
    if cfg["ocr"]["language"] not in languages:
        return False, f"Tesseract chưa có ngôn ngữ '{cfg['ocr']['language']}'"
    return True, "OK"


def _ocr_page(data: bytes, page_index: int, cfg: dict[str, Any]) -> str:
    import pymupdf
    import pytesseract
    from PIL import Image

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        pixmap = pdf[page_index].get_pixmap(dpi=cfg["ocr"]["dpi"])
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    return pytesseract.image_to_string(image, lang=cfg["ocr"]["language"])


def extract_pages(data: bytes, cfg: dict[str, Any]) -> list[tuple[str, str]]:
    """[(method, text)] per page, 1:1 with the PDF's pages."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError("PDF_ENCRYPTED", "PDF có mật khẩu, không đọc được")
        pages = list(reader.pages)
    except DocumentError:
        raise
    except (PdfReadError, ValueError, KeyError) as exc:
        raise DocumentError("PDF_UNREADABLE", "Không đọc được PDF", details=str(exc)[:200]) from exc
    minimum = cfg["min_text_chars_per_page"]
    usable, _ = ocr_available(cfg)
    budget = cfg["ocr"]["max_pages"]
    out = []
    for index, page in enumerate(pages):
        try:
            text = clean_text(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one malformed page must not lose the others
            text = ""
        if len(text) >= minimum:
            out.append(("text", text))
        elif usable and budget > 0:
            budget -= 1
            out.append(("ocr", clean_text(_ocr_page(data, index, cfg))))
        else:
            out.append(("none", text))
    return out


def text_status(pages: list[tuple[str, str]]) -> str:
    methods = {m for m, _ in pages}
    if "none" not in methods:
        return "OCR_DONE" if "ocr" in methods else "EXTRACTED"
    return "NO_TEXT_LAYER" if methods == {"none"} else "PARTIAL_TEXT"


def store_pdf(engine, data: bytes, meta: dict[str, Any], cfg: dict[str, Any]) -> Document:
    """Persist once per SHA-256 (the same file uploaded twice is one document)."""
    if not data.startswith(b"%PDF-"):
        raise DocumentError("NOT_A_PDF", "Tệp không phải PDF")
    if len(data) > cfg["max_upload_mb"] * 1024 * 1024:
        raise DocumentError("FILE_TOO_LARGE", f"Tệp vượt {cfg['max_upload_mb']} MB", 413)
    digest = hashlib.sha256(data).hexdigest()
    with Session(engine) as session:
        existing = session.scalar(select(Document).where(Document.sha256 == digest))
        if existing is not None:
            session.expunge(existing)
            return existing
    pages = extract_pages(data, cfg)
    path = storage_dir(cfg) / f"{digest}.pdf"
    if not path.exists():
        path.write_bytes(data)
    year = meta.get("fiscal_year")
    available, inferred = meta.get("published_at"), False
    if available is None and meta["doc_type"] == "annual_report" and year:
        lag = cfg["annual_report_publication_lag_days"]
        available, inferred = date(year, 12, 31) + timedelta(days=lag), True
    flags = list(meta.get("flags") or [])
    if inferred:
        flags.append("PUBLICATION_INFERRED")
    status = text_status(pages)
    if status in ("NO_TEXT_LAYER", "PARTIAL_TEXT"):
        flags.append("TEXT_NOT_EXTRACTED_ON_SOME_PAGES")
    document = Document(
        sha256=digest,
        symbol=meta["symbol"].upper(),
        doc_type=meta["doc_type"],
        fiscal_year=year,
        period=meta.get("period"),
        title=meta.get("title") or meta["file_name"],
        file_name=meta["file_name"][:200],
        relative_path=path.relative_to(PROJECT_ROOT).as_posix(),
        size_bytes=len(data),
        pages=len(pages),
        source=meta["source"],
        source_url=meta.get("source_url"),
        license=meta["license"],
        catalog_id=meta.get("catalog_id"),
        published_at=meta.get("published_at"),
        available_at=available,
        publication_inferred=inferred,
        text_status=status,
        text_pages=sum(m == "text" for m, _ in pages),
        ocr_pages=sum(m == "ocr" for m, _ in pages),
        flags=flags,
        created_at=datetime.now(UTC),
    )
    with Session(engine) as session:
        session.add(document)
        session.flush()
        session.add_all(
            DocumentPage(document_id=document.id, page_no=i, method=m, text=t)
            for i, (m, t) in enumerate(pages, start=1)
        )
        session.commit()
        session.refresh(document)
        session.expunge(document)
    logger.info("document stored id=%s pages=%s status=%s", document.id, len(pages), status)
    return document


def reextract(engine, document_id: int, cfg: dict[str, Any]) -> Document:
    """Extract the stored PDF again (after an extractor fix); FTS follows via triggers."""
    with Session(engine) as session:
        document = session.get(Document, document_id)
        if document is None:
            raise DocumentError("DOCUMENT_NOT_FOUND", "Không tìm thấy tài liệu", 404)
        pages = extract_pages((PROJECT_ROOT / document.relative_path).read_bytes(), cfg)
        for row in session.scalars(
            select(DocumentPage).where(DocumentPage.document_id == document_id)
        ):
            session.delete(row)
        session.flush()
        session.add_all(
            DocumentPage(document_id=document_id, page_no=i, method=m, text=t)
            for i, (m, t) in enumerate(pages, start=1)
        )
        status = text_status(pages)
        flags = [f for f in document.flags or [] if f != "TEXT_NOT_EXTRACTED_ON_SOME_PAGES"]
        if status in ("NO_TEXT_LAYER", "PARTIAL_TEXT"):
            flags.append("TEXT_NOT_EXTRACTED_ON_SOME_PAGES")
        document.text_status, document.flags = status, flags
        document.text_pages = sum(m == "text" for m, _ in pages)
        document.ocr_pages = sum(m == "ocr" for m, _ in pages)
        session.commit()
        session.refresh(document)
        session.expunge(document)
        return document
