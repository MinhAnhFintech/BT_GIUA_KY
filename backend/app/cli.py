"""Chạy ETL thủ công, dùng cho lần nạp dữ liệu đầu tiên hoặc debug.

    python -m app.cli symbols
    python -m app.cli prices [--tickers FPT,VCB]
    python -m app.cli financials [--tickers FPT,VCB]
    python -m app.cli news [--tickers FPT,VCB]
    python -m app.cli documents [--tickers FPT,VCB]      # danh mục mọi PDF (BCTC, BCTN, nghị quyết...)
    python -m app.cli mine-docs [--tickers FPT] [--force]  # tải + bóc tách BCTC năm, BCTC quý, BCTN mới nhất
    python -m app.cli export-docs [--tickers FPT,VCB] --file ket_qua.json  # xuất kết quả đã bóc tách (chia việc nhiều máy)
    python -m app.cli import-docs --file ket_qua.json                       # gộp kết quả từ máy khác vào DB này
    python -m app.cli all
"""

import argparse
import json
from pathlib import Path

from app.core.database import SessionLocal
from app.core.logging import setup_logging
from app.services.document_service import DocumentService, export_results, import_results
from app.services.sync_service import DataSyncService


def main() -> None:
    parser = argparse.ArgumentParser(description="ETL dữ liệu chứng khoán từ vnstock")
    parser.add_argument("command", choices=["symbols", "prices", "financials", "news", "documents", "mine-docs", "export-docs", "import-docs", "all"])
    parser.add_argument("--tickers", help="Danh sách mã, phân tách bằng dấu phẩy (mặc định: rổ theo dõi)")
    parser.add_argument("--force", action="store_true", help="mine-docs: bóc tách lại cả tài liệu đã xong")
    parser.add_argument("--file", help="export-docs / import-docs: đường dẫn file JSON")
    args = parser.parse_args()
    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else None

    setup_logging()
    if args.command in ("export-docs", "import-docs"):
        if not args.file:
            parser.error("cần --file")
        with SessionLocal() as db:
            if args.command == "export-docs":
                payload = export_results(db, tickers)
                Path(args.file).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                print(f"Đã xuất {len(payload['documents'])} tài liệu, {len(payload['annual_reports'])} BCTN -> {args.file}")
            else:
                counts = import_results(db, json.loads(Path(args.file).read_text(encoding="utf-8")))
                print(f"Đã nhập {counts['documents']} tài liệu, {counts['annual_reports']} BCTN"
                      + (f" (bỏ qua {counts['skipped_tickers']} tài liệu của mã chưa có)" if counts["skipped_tickers"] else ""))
        return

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
