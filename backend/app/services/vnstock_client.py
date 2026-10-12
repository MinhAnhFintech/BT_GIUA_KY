"""Lớp Extract: bao bọc mọi lời gọi tới thư viện vnstock.

- Tuần tự hoá và giãn nhịp các lời gọi để không vượt hạn mức (Community: 60 lượt/phút).
- Thử lại khi lỗi mạng hoặc bị giới hạn tốc độ.
- Nuốt các banner/quảng cáo vnstock in ra stdout, ghi lại ở mức DEBUG.
"""

import contextlib
import io
import logging
import os
import threading
import time
import warnings
from collections.abc import Callable
from datetime import date
from typing import Any, TypeVar

import pandas as pd

from app.core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

PRIMARY_SOURCE = "vci"
# KBS chỉ dùng dự phòng cho giá: BCTC của KBS bị gán nhãn năm ngược (đã kiểm chứng với FPT)
FALLBACK_PRICE_SOURCE = "kbs"

if settings.VNSTOCK_API_KEY:
    os.environ.setdefault("VNSTOCK_API_KEY", settings.VNSTOCK_API_KEY)

# Cảnh báo nội bộ của vnstock với pandas mới, không ảnh hưởng dữ liệu
warnings.filterwarnings("ignore", message="Downcasting object dtype arrays", category=FutureWarning)

_call_lock = threading.Lock()
_last_call_at = 0.0


def _call(fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    global _last_call_at
    from vnai.beam.quota import RateLimitExceeded

    attempts = settings.VNSTOCK_MAX_ATTEMPTS
    error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        # Giữ lock trong cả lời gọi: các job chạy song song dùng chung một hạn mức
        with _call_lock:
            wait = _last_call_at + settings.VNSTOCK_MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            buffer = io.StringIO()
            try:
                with contextlib.redirect_stdout(buffer):
                    return fn(*args, **kwargs)
            except RateLimitExceeded as exc:
                retry_after = float(getattr(exc, "retry_after", None) or 60)
                logger.warning("vnstock rate limit, chờ %.0fs (lần %d/%d)", retry_after, attempt, attempts)
                error = exc
                time.sleep(retry_after)
            except (Exception, SystemExit) as exc:  # vnstock đôi khi gọi sys.exit khi lỗi
                error = exc
                logger.warning("vnstock lỗi %s: %s (lần %d/%d)", fn.__qualname__, exc, attempt, attempts)
                if attempt < attempts:
                    time.sleep(2**attempt)
            finally:
                _last_call_at = time.monotonic()
                if buffer.getvalue().strip():
                    logger.debug("vnstock stdout: %s", buffer.getvalue().strip()[:500])
    raise RuntimeError(f"vnstock {fn.__qualname__} thất bại sau {attempts} lần: {error}") from (
        error if isinstance(error, Exception) else None
    )


# ---------------------------------------------------------------- Listing


def fetch_listing() -> pd.DataFrame:
    """Toàn bộ mã niêm yết: symbol, exchange (HSX/HNX/UPCOM), type, organ_name, organ_short_name."""
    from vnstock import Listing

    return _call(Listing(source=PRIMARY_SOURCE).symbols_by_exchange)


def fetch_industries() -> pd.DataFrame:
    """Phân ngành ICB theo mã: symbol, icb_level, icb_name."""
    from vnstock import Listing

    return _call(Listing(source=PRIMARY_SOURCE).symbols_by_industries)


def fetch_group(group: str = "VN30") -> list[str]:
    from vnstock import Listing

    result = _call(Listing(source=PRIMARY_SOURCE).symbols_by_group, group=group)
    return [str(s).upper() for s in list(result)]


def fetch_company_overview(ticker: str) -> dict[str, Any]:
    """Thông tin tổng quan: số cổ phiếu lưu hành hiện tại, loại hình DN (com_type_code), ..."""
    from vnstock import Company

    df = _call(Company(source=PRIMARY_SOURCE, symbol=ticker).overview)
    if df is None or df.empty:
        return {}
    # VCI trả trùng tên cột (vd 'issue_share' xuất hiện 4 lần với 2 giá trị khác nhau) -> giữ cột đầu
    row = df.loc[:, ~df.columns.duplicated()].iloc[0]
    return row.to_dict()


# ---------------------------------------------------------------- Quote


def fetch_price_history(ticker: str, start: date, end: date) -> tuple[pd.DataFrame, str]:
    """OHLCV ngày. Trả về (DataFrame, nguồn đã dùng). Đơn vị giá: nghìn đồng."""
    from vnstock import Quote

    last_error: Exception | None = None
    for source in (PRIMARY_SOURCE, FALLBACK_PRICE_SOURCE):
        try:
            df = _call(
                Quote(source=source, symbol=ticker).history,
                start=start.isoformat(),
                end=end.isoformat(),
                interval="1D",
            )
            if df is not None and not df.empty:
                return df, source
        except RuntimeError as exc:
            last_error = exc
        logger.warning("%s: nguồn %s không trả giá, thử nguồn khác", ticker, source)
    raise RuntimeError(f"Không lấy được giá {ticker}: {last_error}")


# ---------------------------------------------------------------- Finance


def fetch_financial_statements(ticker: str, period: str) -> dict[str, pd.DataFrame]:
    """BCTC từ VCI. period: 'year' hoặc 'quarter'. Giá trị đơn vị đồng."""
    from vnstock import Finance

    finance = Finance(source=PRIMARY_SOURCE, symbol=ticker, period=period)
    return {
        "income_statement": _call(finance.income_statement),
        "balance_sheet": _call(finance.balance_sheet),
        "cash_flow": _call(finance.cash_flow),
    }
