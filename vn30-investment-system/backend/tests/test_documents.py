"""Stage 5: company documents (Zenodo index, upload, text, FTS5, summaries with pages).

Every PDF here is generated in the test and labelled SYNTHETIC/TEST_ONLY; no real report
content is stored in the repository. Network calls are replaced by in-memory fakes.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Document, DocumentCatalogEntry
from backend.app.db.session import initialize_database
from backend.app.documents import DocumentError, load_documents_config

PAGE_TEXT = [
    "TEST_ONLY SYNTHETIC. Doanh thu thuần năm 2025 đạt 1.234 tỷ đồng. "
    "Lợi nhuận sau thuế tăng 12% so với năm trước.",
    "TEST_ONLY SYNTHETIC. Đại hội đồng cổ đông thông qua chia cổ tức bằng tiền tỷ lệ 15%. "
    "Kế hoạch năm 2026 là tăng trưởng doanh thu 10%.",
    "",  # a page without a text layer, like a scanned page
]


def make_pdf(pages=PAGE_TEXT) -> bytes:
    import matplotlib
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font = f"{matplotlib.get_data_path()}/fonts/ttf/DejaVuSans.ttf"
    pdfmetrics.registerFont(TTFont("DejaVuTest", font))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for body in pages:
        pdf.setFont("DejaVuTest", 10)
        y = 800
        for sentence in body.split(". "):
            pdf.drawString(40, y, sentence)
            y -= 16
        if not body:
            pdf.rect(40, 600, 200, 100)  # drawing only, no text
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def cfg():
    value = copy.deepcopy(load_documents_config())
    value["ocr"]["enabled"] = False  # deterministic: OCR availability is tested separately
    return value


@pytest.fixture
def engine(tmp_path, monkeypatch):
    from backend.app.core import config

    monkeypatch.setattr("backend.app.documents.ingest.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("backend.app.documents.PROJECT_ROOT", tmp_path)
    assert config.PROJECT_ROOT != tmp_path
    return initialize_database(tmp_path / "docs.sqlite3")


def store(engine, cfg, data=None, **meta):
    from backend.app.documents.ingest import store_pdf

    base = {
        "symbol": "FPT",
        "doc_type": "annual_report",
        "fiscal_year": 2025,
        "file_name": "TEST_ONLY.pdf",
        "source": "upload",
        "license": "TEST_ONLY",
    }
    return store_pdf(engine, data or make_pdf(), {**base, **meta}, cfg)


def test_pdf_pages_are_extracted_and_a_page_without_text_is_flagged(engine, cfg):
    data = make_pdf()
    document = store(engine, cfg, data)
    assert document.pages == 3 and document.text_pages == 2
    assert document.text_status == "PARTIAL_TEXT"
    assert "TEXT_NOT_EXTRACTED_ON_SOME_PAGES" in document.flags
    # Annual report without a publication date: inferred, flagged, never silently "known".
    assert document.publication_inferred and "PUBLICATION_INFERRED" in document.flags
    assert document.available_at == date(2025, 12, 31) + __import__("datetime").timedelta(110)
    again = store(engine, cfg, data, symbol="VCB")
    assert again.id == document.id and again.symbol == "FPT"  # same SHA-256: one document


def test_non_pdf_and_oversized_files_are_refused(engine, cfg):
    with pytest.raises(DocumentError) as error:
        store(engine, cfg, data=b"<html>not a pdf</html>")
    assert error.value.code == "NOT_A_PDF"
    small = {**cfg, "max_upload_mb": 0}
    with pytest.raises(DocumentError) as error:
        store(engine, small)
    assert error.value.code == "FILE_TOO_LARGE"


def test_fts_finds_pages_without_diacritics_and_returns_plain_segments(engine, cfg):
    from backend.app.documents.search import search

    store(engine, cfg)
    hits, total = search(engine, "loi nhuan sau thue")
    assert total == 1 and hits[0]["page"] == 1
    assert any(part["match"] for part in hits[0]["snippet"])
    assert all(set(part) == {"text", "match"} for part in hits[0]["snippet"])
    hits, _ = search(engine, "cổ tức")
    assert [h["page"] for h in hits] == [2]
    assert search(engine, "không có cụm này")[1] == 0
    # FTS5 operators typed by a user are data, not syntax.
    for hostile in ['"; DROP TABLE documents; --', "a OR b NEAR(c", "lợi* AND -x", "^col:x"]:
        search(engine, hostile)
    with pytest.raises(DocumentError):
        search(engine, '  ""  ')


def test_search_filters_by_symbol_type_and_year(engine, cfg):
    from backend.app.documents.search import search

    store(engine, cfg)
    assert search(engine, "cổ tức", symbol="VCB")[1] == 0
    assert search(engine, "cổ tức", doc_type="financial_statement_quarter")[1] == 0
    assert search(engine, "cổ tức", year=2024)[1] == 0
    assert search(engine, "cổ tức", symbol="FPT", doc_type="annual_report", year=2025)[1] == 1


def test_summary_quotes_sentences_with_their_page_or_says_not_found(engine, cfg):
    from backend.app.documents.search import summarize

    document = store(engine, cfg)
    topics = cfg["summary"]["topics"]
    dividend = summarize(engine, document.id, topics["co_tuc"]["terms"], cfg)
    assert dividend and {s["page"] for s in dividend} == {2}
    assert all(s["text"] in " ".join(PAGE_TEXT[1].split(". ")) or s["page"] == 2 for s in dividend)
    results = summarize(engine, document.id, topics["ket_qua_kinh_doanh"]["terms"], cfg)
    assert [s["page"] for s in results] == sorted(s["page"] for s in results)
    assert any("Lợi nhuận sau thuế" in s["text"] and s["page"] == 1 for s in results)
    assert summarize(engine, document.id, ["trái phiếu chuyển đổi"], cfg) == []


def _index_csv(rows):
    out = io.StringIO()
    fields = [
        "record_id", "ticker_folder", "ticker_file", "year_full", "archive_period",
        "document_type", "file_name", "relative_path", "file_size_bytes", "file_size_mb",
        "sha256", "status", "notes",
    ]  # fmt: skip
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({f: row.get(f, "") for f in fields})
    return ("﻿" + out.getvalue()).encode("utf-8")


def _row(symbol, year, data, period="2021_2025"):
    return {
        "record_id": f"{symbol}_{year}",
        "ticker_folder": symbol,
        "ticker_file": symbol,
        "year_full": str(year),
        "archive_period": period,
        "file_name": f"{symbol}_{str(year)[2:]}CN_BCTN.pdf",
        "relative_path": f"{symbol}/{symbol}_{str(year)[2:]}CN_BCTN.pdf",
        "file_size_bytes": str(len(data)),
        "sha256": hashlib.sha256(data).hexdigest(),
        "status": "ok",
    }


def fake_zenodo(cfg, license_id, rows):
    record = {
        "doi": cfg["zenodo"]["doi"],
        "metadata": {"license": {"id": license_id}, "access_right": "open", "version": "1.0.0"},
        "files": [{"key": "file_index_full.csv", "links": {"self": "mem://index"}}],
    }
    pages = {
        f"{cfg['zenodo']['api']}/{cfg['zenodo']['record_id']}": json.dumps(record).encode(),
        "mem://index": _index_csv(rows),
    }
    return lambda url: pages[url]


def test_index_with_a_licence_not_allowed_is_refused_before_storing(engine, cfg):
    from backend.app.documents.catalog import import_index

    get = fake_zenodo(cfg, "cc-by-nc-nd-4.0", [_row("FPT", 2024, b"%PDF-x")])
    with pytest.raises(DocumentError) as error:
        import_index(engine, cfg, ["FPT"], get)
    assert error.value.code == "LICENSE_NOT_ALLOWED"
    with Session(engine) as session:
        assert session.scalars(select(DocumentCatalogEntry)).all() == []


def test_index_import_keeps_configured_symbols_and_marks_reused_tickers(engine, cfg):
    from backend.app.documents.catalog import import_index

    rows = [
        _row("FPT", 2024, b"%PDF-a"),
        _row("VPL", 2008, b"%PDF-b", "2006_2010"),
        _row("VPL", 2025, b"%PDF-c"),
        _row("AAA", 2024, b"%PDF-d"),  # not in the selection
        {**_row("VCB", 2024, b"%PDF-e"), "status": "needs_review"},
    ]
    result = import_index(engine, cfg, ["FPT", "VPL", "VCB"], fake_zenodo(cfg, "cc-by-4.0", rows))
    assert result["rows"] == 3 and result["missing"] == ["VCB"]
    assert result["skipped"] == {"status_not_ok": 1} and result["license"] == "cc-by-4.0"
    with Session(engine) as session:
        entries = {
            (e.symbol, e.fiscal_year): e for e in session.scalars(select(DocumentCatalogEntry))
        }
    assert entries["VPL", 2008].note and entries["VPL", 2025].note is None
    assert entries["VPL", 2008].archive == "vn_bctn_2006_2010.zip"
    assert entries["FPT", 2024].member_path == "full_data/FPT/FPT_24CN_BCTN.pdf"
    # Re-import is idempotent (unique source + record key).
    import_index(engine, cfg, ["FPT", "VPL", "VCB"], fake_zenodo(cfg, "cc-by-4.0", rows))
    with Session(engine) as session:
        assert len(session.scalars(select(DocumentCatalogEntry)).all()) == 3


def _zip_with(member, data):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, data)
    buffer.seek(0)
    return buffer


def test_remote_member_is_refused_when_its_sha256_differs_from_the_index():
    from backend.app.documents.remote_zip import read_member

    data = make_pdf()
    good = hashlib.sha256(data).hexdigest()
    opener = lambda url: _zip_with("full_data/FPT/x.pdf", data)  # noqa: E731
    assert read_member("mem://zip", "full_data/FPT/x.pdf", good, len(data), opener) == data
    with pytest.raises(ValueError, match="SHA256"):
        read_member("mem://zip", "full_data/FPT/x.pdf", "0" * 64, None, opener)
    with pytest.raises(FileNotFoundError):
        read_member("mem://zip", "full_data/FPT/missing.pdf", good, None, opener)


def test_fetch_stores_catalog_documents_once_with_licence_and_provenance(engine, cfg):
    from backend.app.documents.catalog import fetch_documents, import_index
    from backend.app.jobs.control import NullControl

    data = make_pdf()
    import_index(engine, cfg, ["FPT"], fake_zenodo(cfg, "cc-by-4.0", [_row("FPT", 2024, data)]))
    with Session(engine) as session:
        entry_id = session.scalar(select(DocumentCatalogEntry.id))
    calls = []

    def reader(url, member, sha, size):
        calls.append((url, member))
        return data

    first = fetch_documents(engine, cfg, [entry_id], NullControl(), reader)
    second = fetch_documents(engine, cfg, [entry_id], NullControl(), reader)
    assert first["documents"][0]["status"] == "STORED"
    assert second["documents"][0]["status"] == "ALREADY_STORED" and len(calls) == 1
    assert calls[0][0].endswith("/files/vn_bctn_2021_2025.zip/content")
    with Session(engine) as session:
        document = session.scalar(select(Document))
    assert document.license == "CC-BY-4.0" and document.source == "zenodo:20949551"
    assert "10.5281/zenodo.20949551" in document.source_url
    assert document.publication_inferred and document.catalog_id == entry_id


def test_ocr_is_optional_and_says_why_it_is_unavailable(cfg, monkeypatch):
    from backend.app.documents import ingest

    assert ingest.ocr_available(cfg) == (False, "OCR tắt trong config")
    enabled = {**cfg, "ocr": {**cfg["ocr"], "enabled": True}}
    monkeypatch.setattr(ingest.shutil, "which", lambda name: None)
    assert ingest.ocr_available(enabled) == (False, "Chưa cài Tesseract OCR")


# --- API --------------------------------------------------------------------------------------


@pytest.fixture
def api(engine, monkeypatch, tmp_path, cfg):
    from backend.app.api import main

    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(main, "_documents_cfg", lambda: cfg)
    return TestClient(main.app, base_url="http://127.0.0.1:8000")


def upload(api, data, **form):
    fields = {"symbol": "FPT", "doc_type": "annual_report", "fiscal_year": "2025", **form}
    return api.post(
        "/api/documents/upload",
        data=fields,
        files={"file": ("bao-cao.pdf", data, "application/pdf")},
    )


def test_api_upload_search_page_summary_and_file(api):
    response = upload(api, make_pdf(), source_url="https://example.invalid/fpt.pdf")
    assert response.status_code == 201, response.text
    document = response.json()
    assert (
        document["license"].startswith("Người dùng tải lên") and "USER_UPLOAD" in document["flags"]
    )
    listing = api.get("/api/documents", params={"symbol": "FPT", "q": "lợi nhuận"}).json()
    assert listing["hits_total"] == 1 and listing["hits"][0]["page"] == 1
    empty = api.get("/api/documents", params={"q": "trái phiếu chuyển đổi"}).json()
    assert empty["hits"] == [] and empty["not_found_message"].startswith("Không tìm thấy")
    page = api.get(f"/api/documents/{document['id']}/pages/2").json()
    assert page["method"] == "text" and "cổ tức" in page["text"] and "trang 2" in page["citation"]
    summary = api.get(f"/api/documents/{document['id']}/summary", params={"topic": "co_tuc"}).json()
    assert summary["found"] and {s["page"] for s in summary["sentences"]} == {2}
    missing = api.get(
        f"/api/documents/{document['id']}/summary", params={"q": "trái phiếu chuyển đổi"}
    ).json()
    assert missing["found"] is False and missing["message"].startswith("Không tìm thấy")
    pdf = api.get(document["download_url"])
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF-")
    assert pdf.headers["x-content-type-options"] == "nosniff"


def test_api_rejects_bad_uploads_with_error_envelope(api):
    cases = [
        (upload(api, b"not a pdf"), 422, "NOT_A_PDF"),
        (upload(api, make_pdf(), symbol="AAA"), 422, "SYMBOL_NOT_IN_UNIVERSE"),
        (upload(api, make_pdf(), doc_type="video"), 422, "UNKNOWN_DOCUMENT_TYPE"),
        (upload(api, make_pdf(), source_url="javascript:alert(1)"), 422, "INVALID_SOURCE_URL"),
        (upload(api, make_pdf(), published_at="2999-01-01"), 422, "FUTURE_PUBLICATION"),
        (api.get("/api/documents/999"), 404, "DOCUMENT_NOT_FOUND"),
        (api.get("/api/documents/1/summary", params={"topic": "x"}), 404, "DOCUMENT_NOT_FOUND"),
    ]
    for response, status, code in cases:
        assert response.status_code == status, (code, response.text)
        assert response.json()["error"]["code"] == code


def test_api_coverage_lists_every_symbol_and_says_chua_co(api):
    body = api.get("/api/documents/coverage").json()
    assert body["symbols_total"] == 30 and len(body["rows"]) == 30
    assert body["symbols_with_documents"] == 0
    assert {r["status"] for r in body["rows"]} == {"CHUA_CO"}
    assert body["license"] == "CC-BY-4.0" and "zenodo.20949551" in body["attribution"]
    assert body["ocr"]["available"] is False and body["ocr"]["reason"]
    upload(api, make_pdf())
    rows = {r["symbol"]: r for r in api.get("/api/documents/coverage").json()["rows"]}
    assert rows["FPT"]["status"] == "CO_TAI_LIEU" and rows["FPT"]["stored"] == 1


def test_glyph_names_from_fonts_without_tounicode_are_decoded():
    from backend.app.documents.ingest import clean_text, decode_glyph_names

    raw = "Ho/uni1EA1t đ/uni1ED9ng thu th/uni1EADp d/uni1EEF li/uni1EC7u"
    assert decode_glyph_names(raw) == "Hoạt động thu thập dữ liệu"
    assert decode_glyph_names("/uni00410042 /u1EEF") == "AB ữ"
    # Real slashes in text are not glyph names.
    assert clean_text("Nghị định 123/TW. và fpt.com/vi") == "Nghị định 123/TW. và fpt.com/vi"


def test_reextract_replaces_pages_and_keeps_fts_in_sync(engine, cfg, monkeypatch):
    from pypdf import PageObject

    from backend.app.documents import ingest
    from backend.app.documents.search import search

    real = PageObject.extract_text
    garbled = (
        "TEST_ONLY SYNTHETIC: l/uni1EE3i nhu/uni1EADn r/uni00F2ng t/uni0103ng m/uni1EA1nh "
        "n/uni0103m nay"
    )
    monkeypatch.setattr(PageObject, "extract_text", lambda self, *a, **k: garbled)
    document = store(engine, cfg)
    hits, total = search(engine, "lợi nhuận ròng")  # decoded by the real extraction path
    assert total == 3 and document.text_pages == 3
    monkeypatch.setattr(PageObject, "extract_text", real)
    again = ingest.reextract(engine, document.id, cfg)
    assert again.pages == document.pages and again.text_pages == 2
    hits, total = search(engine, "cổ tức")
    assert total == 1 and hits[0]["page"] == 2
    assert search(engine, "ròng tăng mạnh")[1] == 0  # the old page text left the FTS index


def test_accented_query_matches_only_the_accented_words(engine, cfg):
    from backend.app.documents.search import search

    pages = [
        "TEST_ONLY SYNTHETIC. Trên cơ sở mở rộng nguồn dữ liệu, công ty tiếp tục hoàn thiện",
        "TEST_ONLY SYNTHETIC. Đại hội đồng cổ đông thông qua chia cổ tức bằng tiền mặt 15%",
    ]
    store(engine, cfg, make_pdf(pages))
    folded, total = search(engine, "co tuc")
    assert total == 2  # no tone marks typed: both pages ("cơ … tục" and "cổ tức")
    hits, total = search(engine, "cổ tức")
    assert total == 1 and hits[0]["page"] == 2
    marked = {part["text"] for part in hits[0]["snippet"] if part["match"]}
    assert marked == {"cổ", "tức"}  # two AND-ed words; never the unaccented "cơ"/"tục"
    hits, total = search(engine, '"cổ tức"')
    assert total == 1 and [p["text"] for p in hits[0]["snippet"] if p["match"]] == ["cổ tức"]


def test_summary_sentences_join_pdf_line_breaks_inside_a_paragraph():
    from backend.app.documents.search import sentences

    body = (
        "Kết thúc năm 2025, doanh thu của Tập đoàn đạt 1.000 tỷ đồng,\n"
        "lợi nhuận trước thuế đạt 100 tỷ đồng. Cổ tức tiền mặt 20%.\n\nBảng 1"
    )
    assert sentences(body, 400) == [
        "Kết thúc năm 2025, doanh thu của Tập đoàn đạt 1.000 tỷ đồng, lợi nhuận trước thuế "
        "đạt 100 tỷ đồng.",
        "Cổ tức tiền mặt 20%.",
        "Bảng 1",
    ]
    long_table = "\n".join(f"Dòng {i} số liệu {i * 10}" for i in range(60))
    assert sentences(long_table, 100)[:2] == ["Dòng 0 số liệu 0", "Dòng 1 số liệu 10"]
