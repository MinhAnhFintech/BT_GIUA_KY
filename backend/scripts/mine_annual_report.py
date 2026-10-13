"""Script độc lập: tải Báo cáo thường niên (PDF), bóc tách Tầm nhìn / Rủi ro / Kế hoạch doanh thu,
lưu JSON vào annual_reports.extracted_data.

    # 2 báo cáo mẫu của FPT (tải từ trang Nhà đầu tư fpt.com)
    python scripts/mine_annual_report.py --samples

    # Báo cáo bất kỳ: URL hoặc file PDF có sẵn
    python scripts/mine_annual_report.py --ticker VNM --year 2025 --url https://.../bctn.pdf
    python scripts/mine_annual_report.py --ticker VNM --year 2025 --file D:/bctn_vnm_2025.pdf

    # Chỉ in kết quả, không ghi DB
    python scripts/mine_annual_report.py --samples --dry-run
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.models import ExtractionStatus  # noqa: E402
from app.repositories import InsightRepository, StockRepository  # noqa: E402
from app.services import annual_report_miner as miner  # noqa: E402

logger = logging.getLogger("mine_annual_report")

# Báo cáo mẫu: nguồn chính thức https://fpt.com/vi/nha-dau-tu/bao-cao-thuong-nien
SAMPLES = [
    ("FPT", 2023, "https://fpt.com/api/media/bctn_fpt_2023_vn_aea384ead8.pdf"),
    ("FPT", 2025, "https://fpt.com/api/media/BCTN_2025_ad403f779b.pdf"),
]
MAX_PDF_BYTES = 80 * 1024 * 1024
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}


def download(url: str, target: Path) -> Path:
    if target.exists() and target.stat().st_size > 0:
        logger.info("Đã có file %s, bỏ qua tải", target)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    logger.info("Tải %s", url)
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        size = 0
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(1 << 16):
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise RuntimeError(f"File vượt {MAX_PDF_BYTES >> 20} MB")
                fh.write(chunk)
    with open(tmp, "rb") as fh:
        if fh.read(5) != b"%PDF-":
            tmp.unlink(missing_ok=True)
            raise RuntimeError("Nội dung tải về không phải PDF")
    tmp.replace(target)
    logger.info("Đã lưu %s (%.1f MB)", target, size / 1e6)
    return target


def process(ticker: str, year: int, url: str | None, file: Path | None, dry_run: bool) -> dict:
    pdf = file or download(url, BACKEND_DIR / settings.ANNUAL_REPORT_DIR / f"{ticker}_{year}.pdf")
    if dry_run:
        return miner.mine(pdf, year)

    with SessionLocal() as db:
        stock = StockRepository(db).get_by_ticker(ticker)
        if stock is None:
            raise SystemExit(f"Mã {ticker} chưa có trong bảng stocks - chạy 'python -m app.cli symbols' trước")
        repo = InsightRepository(db)
        record = repo.upsert_annual_report(
            stock.id, year, source_url=url, file_path=str(pdf), status=ExtractionStatus.PROCESSING, error_message=None
        )
        db.commit()
        try:
            data = miner.mine(pdf, year)
        except Exception as exc:
            record.status = ExtractionStatus.FAILED
            record.error_message = str(exc)[:2000]
            db.commit()
            raise
        record.extracted_data = data
        record.status = ExtractionStatus.COMPLETED
        db.commit()
        logger.info(
            "%s %d: %d rủi ro, kế hoạch DT=%s, %d cảnh báo",
            ticker, year, len(data["risks"]), (data["revenue_plan"] or {}).get("revenue"), len(data["warnings"]),
        )
        return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Bóc tách Báo cáo thường niên PDF")
    parser.add_argument("--samples", action="store_true", help="Chạy 2 báo cáo mẫu của FPT (2023, 2025)")
    parser.add_argument("--ticker")
    parser.add_argument("--year", type=int, help="Năm của báo cáo (năm tài chính được báo cáo)")
    parser.add_argument("--url")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="In kết quả, không ghi DB")
    args = parser.parse_args()

    setup_logging()
    if args.samples:
        jobs = [(t, y, u, None) for t, y, u in SAMPLES]
    elif args.ticker and args.year and (args.url or args.file):
        jobs = [(args.ticker.upper(), args.year, args.url, args.file)]
    else:
        parser.error("cần --samples hoặc --ticker, --year và (--url | --file)")

    for ticker, year, url, file in jobs:
        data = process(ticker, year, url, file, args.dry_run)
        summary = {
            "ticker": ticker,
            "year": year,
            "vision": [v["text"][:120] + "…" for v in data["vision"]],
            "risks": [r["name"] for r in data["risks"]],
            "revenue_plan": data["revenue_plan"],
            "warnings": data["warnings"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
