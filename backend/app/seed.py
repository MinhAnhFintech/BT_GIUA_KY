"""Nạp dữ liệu mẫu khi database còn trống, để clone về chạy là có số liệu ngay.

    python -m app.seed            # nạp backend/seed/demo_data.zip nếu bảng stocks chưa có dòng nào

Tắt bằng SEED_DEMO_DATA=false. DB đã có dữ liệu thì không thay đổi gì.
"""

import io
import logging
import zipfile
from pathlib import Path

from app.core.config import settings
from app.core.database import engine
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)

SEED_FILE = Path(__file__).resolve().parent.parent / "seed" / "demo_data.zip"
# Bảng cha trước, bảng con sau (khoá ngoại stock_id)
TABLES = ("stocks", "stock_prices", "financial_ratios", "stock_news", "annual_reports", "company_documents")
_LOCK_ID = 7203001


def seed_if_empty() -> bool:
    """Trả về True nếu vừa nạp. Toàn bộ nằm trong một transaction: lỗi giữa chừng thì không ghi gì."""
    if not settings.SEED_DEMO_DATA or not SEED_FILE.exists():
        return False
    conn = engine.raw_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))  # nhiều backend cùng khởi động
            cur.execute("SELECT EXISTS (SELECT 1 FROM stocks)")
            if cur.fetchone()[0]:
                return False
            with zipfile.ZipFile(SEED_FILE) as archive:
                for table in TABLES:
                    text = archive.read(f"{table}.csv").decode("utf-8")
                    columns = text.split("\n", 1)[0].strip()
                    cur.copy_expert(f"COPY {table} ({columns}) FROM STDIN WITH (FORMAT csv, HEADER true)", io.StringIO(text))
                    logger.info("[seed] %s: %d dòng", table, cur.rowcount)
                    cur.execute(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT COALESCE(MAX(id), 1) FROM {table}))"
                    )
        conn.commit()
        return True
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    setup_logging()
    try:
        logger.info("[seed] %s", "Đã nạp dữ liệu mẫu" if seed_if_empty() else "Bỏ qua (DB đã có dữ liệu hoặc đã tắt)")
    except Exception:
        logger.exception("[seed] Không nạp được dữ liệu mẫu; backend vẫn khởi động với DB hiện có")
