"""Import the Zenodo annual-report index for the configured symbols.

The record's licence is read from the Zenodo API first; an index whose licence is not in
``zenodo.allowed_licenses`` is refused before any row is stored. Only index metadata is
stored (ticker, year, file, SHA-256); PDFs are fetched one by one on request.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import DocumentCatalogEntry
from backend.app.documents import DocumentError
from backend.app.documents.remote_zip import USER_AGENT

HttpGet = Callable[[str], bytes]


def http_get(timeout: float) -> HttpGet:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    def get(url: str) -> bytes:
        response = session.get(url, timeout=timeout)
        response.raise_for_status()
        return response.content

    return get


def source_id(cfg: dict[str, Any]) -> str:
    return f"zenodo:{cfg['zenodo']['record_id']}"


def record_metadata(cfg: dict[str, Any], get: HttpGet) -> dict[str, Any]:
    """Licence, version and file links of the record, with the licence check applied."""
    import json

    zen = cfg["zenodo"]
    record = json.loads(get(f"{zen['api']}/{zen['record_id']}"))
    meta = record.get("metadata", {})
    license_id = str((meta.get("license") or {}).get("id", "")).lower()
    if license_id not in [x.lower() for x in zen["allowed_licenses"]]:
        raise DocumentError(
            "LICENSE_NOT_ALLOWED",
            "Giấy phép của bộ dữ liệu không nằm trong danh sách cho phép",
            details={"license": license_id or None, "allowed": zen["allowed_licenses"]},
        )
    if meta.get("access_right") != "open":
        raise DocumentError("ACCESS_NOT_OPEN", "Bộ dữ liệu không ở chế độ truy cập mở")
    files = {f["key"]: f["links"]["self"] for f in record.get("files", [])}
    return {
        "license": license_id,
        "version": meta.get("version"),
        "title": meta.get("title"),
        "publication_date": meta.get("publication_date"),
        "doi": record.get("doi"),
        "files": files,
    }


def parse_index(
    content: bytes, symbols: Iterable[str], cfg: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Rows for ``symbols`` with status ok, mapped to archive and member path."""
    wanted = {s.upper() for s in symbols}
    zen = cfg["zenodo"]
    reuse = cfg.get("ticker_reuse") or {}
    rows, skipped = [], defaultdict(int)
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    required = {"record_id", "ticker_folder", "year_full", "archive_period", "file_name"}
    required |= {"relative_path", "file_size_bytes", "sha256", "status"}
    if not required <= set(reader.fieldnames or []):
        raise DocumentError("INDEX_SCHEMA_INVALID", "Chỉ mục thiếu cột bắt buộc")
    for row in reader:
        symbol = row["ticker_folder"].strip().upper()
        if symbol not in wanted:
            continue
        if row["status"] != "ok":
            skipped["status_not_ok"] += 1
            continue
        if row.get("ticker_file") and row["ticker_file"].strip().upper() != symbol:
            skipped["ticker_mismatch"] += 1
            continue
        year = int(row["year_full"]) if row["year_full"].strip().isdigit() else None
        note = None
        if symbol in reuse and year is not None and year < reuse[symbol]["issuer_since"]:
            note = reuse[symbol]["note"]
        rows.append(
            {
                "record_key": row["record_id"],
                "symbol": symbol,
                "doc_type": zen["document_type"],
                "fiscal_year": year,
                "file_name": row["file_name"],
                "archive": zen["archive_pattern"].format(period=row["archive_period"]),
                "member_path": zen["member_prefix"] + row["relative_path"],
                "size_bytes": int(row["file_size_bytes"]),
                "sha256": row["sha256"].lower(),
                "note": note,
            }
        )
    return rows, dict(skipped)


def import_index(
    engine,
    cfg: dict[str, Any],
    symbols: Iterable[str],
    get: HttpGet | None = None,
) -> dict[str, Any]:
    """Refresh the catalog rows of ``symbols`` from the record's index file."""
    symbols = sorted({s.upper() for s in symbols})
    get = get or http_get(cfg["zenodo"]["request_timeout_seconds"])
    meta = record_metadata(cfg, get)
    index_name = cfg["zenodo"]["index_file"]
    if index_name not in meta["files"]:
        raise DocumentError("INDEX_NOT_FOUND", "Không thấy file chỉ mục trong bản ghi Zenodo")
    content = get(meta["files"][index_name])
    digest = hashlib.sha256(content).hexdigest()
    rows, skipped = parse_index(content, symbols, cfg)
    source = source_id(cfg)
    now = datetime.now(UTC)
    with Session(engine) as session:
        existing = {
            e.record_key: e
            for e in session.scalars(
                select(DocumentCatalogEntry).where(DocumentCatalogEntry.source == source)
            )
        }
        for row in rows:
            entry = existing.get(row["record_key"])
            if entry is None:
                entry = DocumentCatalogEntry(source=source, record_key=row["record_key"])
                session.add(entry)
            for key, value in row.items():
                setattr(entry, key, value)
            entry.license, entry.index_sha256, entry.imported_at = meta["license"], digest, now
        session.commit()
    per_symbol = defaultdict(list)
    for row in rows:
        per_symbol[row["symbol"]].append(row["fiscal_year"])
    return {
        "source": source,
        "doi": meta["doi"],
        "license": meta["license"],
        "version": meta["version"],
        "index_sha256": digest,
        "rows": len(rows),
        "skipped": skipped,
        "symbols_covered": sum(1 for s in symbols if per_symbol.get(s)),
        "symbols_total": len(symbols),
        "missing": [s for s in symbols if not per_symbol.get(s)],
    }


def archive_url(cfg: dict[str, Any], archive: str) -> str:
    zen = cfg["zenodo"]
    return f"{zen['api']}/{zen['record_id']}/files/{archive}/content"


def fetch_documents(engine, cfg: dict[str, Any], catalog_ids: list[int], control, reader=None):
    """Download catalog entries (one PDF each, SHA-256 checked), extract and index them.

    ``control.checkpoint`` runs before each document, so a cancel stops between documents.
    Already stored files (same SHA-256) are not downloaded again.
    """
    from backend.app.db.models import Document
    from backend.app.documents.ingest import store_pdf
    from backend.app.documents.remote_zip import read_member

    with Session(engine) as session:
        entries = session.scalars(
            select(DocumentCatalogEntry).where(DocumentCatalogEntry.id.in_(catalog_ids))
        ).all()
        stored = {
            d.sha256: d.id
            for d in session.scalars(
                select(Document).where(Document.sha256.in_([e.sha256 for e in entries]))
            )
        }
        for entry in entries:
            session.expunge(entry)
    missing = sorted(set(catalog_ids) - {e.id for e in entries})
    if missing:
        raise DocumentError("CATALOG_ENTRY_NOT_FOUND", "Không có trong chỉ mục", 404, missing)
    results = []
    for done, entry in enumerate(sorted(entries, key=lambda e: (e.symbol, e.fiscal_year or 0))):
        control.checkpoint(done, len(entries), f"{entry.symbol} {entry.fiscal_year}")
        if entry.sha256 in stored:
            results.append(
                {
                    "catalog_id": entry.id,
                    "document_id": stored[entry.sha256],
                    "status": "ALREADY_STORED",
                }
            )
            continue
        url = archive_url(cfg, entry.archive)
        data = (reader or read_member)(url, entry.member_path, entry.sha256, entry.size_bytes)
        flags = ["TICKER_REUSED"] if entry.note else []
        document = store_pdf(
            engine,
            data,
            {
                "symbol": entry.symbol,
                "doc_type": entry.doc_type,
                "fiscal_year": entry.fiscal_year,
                "title": f"Báo cáo thường niên {entry.fiscal_year} – {entry.symbol}",
                "file_name": entry.file_name,
                "source": entry.source,
                "source_url": f"https://doi.org/{cfg['zenodo']['doi']} ({entry.archive}"
                f" → {entry.member_path})",
                "license": entry.license.upper(),
                "catalog_id": entry.id,
                "flags": flags,
            },
            cfg,
        )
        stored[entry.sha256] = document.id
        results.append(
            {
                "catalog_id": entry.id,
                "document_id": document.id,
                "status": "STORED",
                "pages": document.pages,
                "text_status": document.text_status,
            }
        )
    control.checkpoint(len(entries), len(entries), "xong")
    return {"documents": results}
