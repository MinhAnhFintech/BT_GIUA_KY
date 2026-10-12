import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import settings

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


def setup_logging() -> None:
    """Log ra console và file xoay vòng logs/app.log (giữ lịch sử chạy của scheduler)."""
    root = logging.getLogger()
    if getattr(root, "_stock_configured", False):
        return

    Path(settings.LOG_DIR).mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(LOG_FORMAT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    file_handler = RotatingFileHandler(
        Path(settings.LOG_DIR) / "app.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    root.setLevel(settings.LOG_LEVEL)
    root.addHandler(console)
    root.addHandler(file_handler)
    root._stock_configured = True  # type: ignore[attr-defined]

    # Thư viện bên thứ ba quá ồn ở mức INFO
    for name in ("urllib3", "vnstock", "vnai"):
        logging.getLogger(name).setLevel(logging.WARNING)
