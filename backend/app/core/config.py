from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Cấu hình ứng dụng, đọc từ biến môi trường hoặc file .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Stock Analysis API"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "logs"

    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/stock_analysis_db"
    DB_ECHO: bool = False

    # Danh sách origin được phép gọi API (frontend Next.js)
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # --- vnstock ---
    VNSTOCK_API_KEY: str | None = None
    # Gói Community giới hạn 60 lượt/phút -> giãn tối thiểu 1.1s giữa 2 lần gọi (~54 lượt/phút)
    VNSTOCK_MIN_INTERVAL: float = 1.1
    VNSTOCK_MAX_ATTEMPTS: int = 3

    # --- ETL ---
    # Lấy giá từ ngày 1/1 của (năm hiện tại - N) để đủ giá định giá cho 8 quý BCTC gần nhất
    PRICE_HISTORY_YEARS: int = 2
    # Số ngày chồng lấn khi sync giá tăng dần, dùng để phát hiện giá bị điều chỉnh (chia tách, cổ tức)
    PRICE_OVERLAP_DAYS: int = 10

    # --- Tin tức & AI (Giai đoạn 5) ---
    NEWS_MIN_INTERVAL: float = 0.5  # giây giữa 2 request tới CafeF
    NEWS_PAGE_SIZE: int = 30  # CafeF trả tối đa 30 tin / trang
    NEWS_MAX_PAGES: int = 3  # lần đầu (hoặc khi cả trang đều là tin mới) lùi thêm trang để có ~3 tháng tin
    SENTIMENT_MODEL: str = "wonrax/phobert-base-vietnamese-sentiment"
    # Dưới ngưỡng tin cậy này thì coi là NEUTRAL (model phân vân giữa các nhãn)
    SENTIMENT_MIN_CONFIDENCE: float = 0.55
    ANNUAL_REPORT_DIR: str = "data/annual_reports"
    DOCUMENT_DIR: str = "data/documents"  # PDF tải từ kho tài liệu CafeF (BCTC, BCTN...)
    # Tự bóc tách tài liệu 10:00 thứ 7 (OCR rất lâu) - mặc định tắt, tự chạy bằng `python -m app.cli mine-docs`
    DOCUMENT_MINING_SCHEDULED: bool = False

    # Nạp seed/demo_data.zip khi DB còn trống (python -m app.seed, tự chạy trong Docker)
    SEED_DEMO_DATA: bool = True

    # --- Scheduler ---
    SCHEDULER_ENABLED: bool = True
    TIMEZONE: str = "Asia/Ho_Chi_Minh"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
