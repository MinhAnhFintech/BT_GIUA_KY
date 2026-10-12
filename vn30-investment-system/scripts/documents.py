"""Company documents from the command line (same code as the API).

python -m scripts.documents import-index            # Zenodo index for the VN30 list
python -m scripts.documents fetch FPT 2025 [VCB 2025 ...]
python -m scripts.documents reextract [--all | ID ...]
python -m scripts.documents coverage                # how many of the 30 have documents
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.documents")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import-index")
    fetch = sub.add_parser("fetch")
    fetch.add_argument("pairs", nargs="+", help="SYMBOL YEAR pairs")
    again = sub.add_parser("reextract")
    again.add_argument("ids", nargs="*", type=int)
    again.add_argument("--all", action="store_true")
    sub.add_parser("coverage")
    args = parser.parse_args(argv)

    from backend.app.core.config import load_settings
    from backend.app.data import store
    from backend.app.db.models import Document, DocumentCatalogEntry
    from backend.app.documents import load_documents_config
    from backend.app.documents.catalog import fetch_documents, import_index, source_id
    from backend.app.documents.ingest import reextract
    from backend.app.jobs.control import NullControl

    cfg = load_documents_config()
    engine = store.engine
    symbols = [s.symbol for s in load_settings().universe.selected]
    if args.command == "import-index":
        print(import_index(engine, cfg, symbols))
    elif args.command == "fetch":
        pairs = list(zip(args.pairs[::2], map(int, args.pairs[1::2]), strict=True))
        with Session(engine) as session:
            ids = [
                session.scalar(
                    select(DocumentCatalogEntry.id).where(
                        DocumentCatalogEntry.source == source_id(cfg),
                        DocumentCatalogEntry.symbol == symbol.upper(),
                        DocumentCatalogEntry.fiscal_year == year,
                    )
                )
                for symbol, year in pairs
            ]
        if None in ids:
            print(
                "Không có trong chỉ mục:", [p for p, i in zip(pairs, ids, strict=True) if i is None]
            )
            return 1
        print(fetch_documents(engine, cfg, ids, NullControl()))
    elif args.command == "reextract":
        with Session(engine) as session:
            ids = args.ids or (list(session.scalars(select(Document.id))) if args.all else [])
        for document_id in ids:
            document = reextract(engine, document_id, cfg)
            print(
                document_id,
                document.symbol,
                document.fiscal_year,
                document.text_status,
                f"{document.text_pages}/{document.pages} trang có chữ",
            )
    else:
        with Session(engine) as session:
            covered = set(
                session.scalars(
                    select(DocumentCatalogEntry.symbol).where(
                        DocumentCatalogEntry.source == source_id(cfg)
                    )
                )
            ) | set(session.scalars(select(Document.symbol)))
        missing = [s for s in symbols if s not in covered]
        print(f"{len(symbols) - len(missing)}/{len(symbols)} mã có tài liệu; chưa có: {missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
