"""Chạy ETL thủ công, dùng cho lần nạp dữ liệu đầu tiên hoặc debug.

    python -m app.cli symbols
    python -m app.cli prices [--tickers FPT,VCB]
    python -m app.cli financials [--tickers FPT,VCB]
    python -m app.cli news [--tickers FPT,VCB]
    python -m app.cli documents [--tickers FPT,VCB]      # danh mục mọi PDF (BCTC, BCTN, nghị quyết...)
    python -m app.cli mine-docs [--tickers FPT] [--force]  # tải + bóc tách BCTC năm, BCTC quý, BCTN mới nhất
    python -m app.cli all
"""

import argparse
import json

from app.core.database import SessionLocal
from app.core.logging import setup_logging
from app.services.document_service import DocumentService
from app.services.sync_service import DataSyncService


def main() -> None:
    parser = argparse.ArgumentParser(description="ETL dữ liệu chứng khoán từ vnstock")
    parser.add_argument("command", choices=["symbols", "prices", "financials", "news", "documents", "mine-docs", "all"])
    parser.add_argument("--tickers", help="Danh sách mã, phân tách bằng dấu phẩy (mặc định: rổ theo dõi)")
    parser.add_argument("--force", action="store_true", help="mine-docs: bóc tách lại cả tài liệu đã xong")
    args = parser.parse_args()
    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else None

    setup_logging()
    with SessionLocal() as db:
        service = DataSyncService(db)
        reports = []
        if args.command in ("symbols", "all"):
            reports.append(service.sync_symbols())
        if args.command in ("prices", "all"):
            reports.append(service.sync_prices(tickers))
        if args.command in ("financials", "all"):
            reports.append(service.sync_financials(tickers))
        if args.command in ("news", "all"):
            reports.append(service.sync_news(tickers))
        if args.command in ("documents", "all"):
            reports.append(DocumentService(db).sync_catalog(tickers))
        if args.command == "mine-docs":  # chạy lâu (OCR): không nằm trong "all"
            reports.append(DocumentService(db).mine_targets(tickers, force=args.force))

    for report in reports:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
