"""Lớp Extract cho tin tức doanh nghiệp từ CafeF.

- Danh sách tin theo mã: endpoint AJAX của trang "Tin doanh nghiệp" (tiêu đề, thời gian, link).
- Tóm tắt: thẻ <meta name="description"> (sapo) của từng bài, chỉ tải cho bài mới.
- Tin công bố thông tin (/du-lieu/...) không có sapo -> chỉ dùng tiêu đề.
"""

import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

from app.core.config import settings

logger = logging.getLogger(__name__)

BASE_URL = "https://cafef.vn"
LIST_URL = f"{BASE_URL}/du-lieu/Ajax/Events_RelatedNews_New.aspx"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9",
}
TZ = ZoneInfo(settings.TIMEZONE)

_lock = threading.Lock()
_last_call_at = 0.0


@dataclass
class NewsItem:
    title: str
    url: str
    published_at: datetime
    source: str = "CafeF"
    summary: str | None = None

    @property
    def is_disclosure(self) -> bool:
        """Tin công bố thông tin (nghị quyết, BCTC, giao dịch nội bộ...) đăng ở mục /du-lieu/."""
        return "/du-lieu/" in self.url


def _get(url: str, **params) -> str:
    """GET có giãn nhịp (lịch sự với máy chủ CafeF) và thử lại khi lỗi mạng."""
    global _last_call_at
    error: Exception | None = None
    for attempt in range(1, 4):
        with _lock:
            wait = _last_call_at + settings.NEWS_MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                resp = requests.get(url, params=params or None, headers=HEADERS, timeout=20)
                resp.raise_for_status()
                resp.encoding = "utf-8"
                return resp.text
            except requests.RequestException as exc:
                error = exc
                logger.warning("CafeF lỗi %s: %s (lần %d/3)", url, exc, attempt)
            finally:
                _last_call_at = time.monotonic()
        time.sleep(2**attempt)
    raise RuntimeError(f"CafeF {url} thất bại: {error}")


def parse_news_list(html: str) -> list[NewsItem]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[NewsItem] = []
    for li in soup.select("ul.News_Title_Link li"):
        link = li.select_one("a.docnhanhTitle")
        stamp = li.select_one("span.timeTitle")
        if link is None or stamp is None or not link.get("href"):
            continue
        try:
            published = datetime.strptime(stamp.get_text(strip=True), "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        except ValueError:
            continue
        href = str(link["href"]).split("?")[0]  # bỏ utm_source để khoá (stock_id, url) ổn định
        url = href if href.startswith("http") else BASE_URL + href
        # Thuộc tính title của CafeF đôi khi bị cắt bởi dấu " chưa escape ('Những "chiến thần"...' -> 'Những')
        # -> lấy bản dài hơn giữa title và chữ trong thẻ <a>
        title = max(_normalize(link.get("title") or ""), _normalize(link.get_text()), key=len)
        if title:
            items.append(NewsItem(title=title, url=url, published_at=published))
    return items


def fetch_news_list(ticker: str, page_size: int = 30, page: int = 1) -> list[NewsItem]:
    """Tin mới nhất trước. CafeF trả tối đa 30 tin / trang."""
    html = _get(
        LIST_URL,
        symbol=ticker.upper(), floorID=0, configID=0, PageIndex=page, PageSize=min(page_size, 30), Type=2,
    )
    return parse_news_list(html)


_META_DESC = re.compile(r'<meta\s+name="description"\s+content="([^"]*)"', re.IGNORECASE)


def fetch_summary(url: str) -> str | None:
    """Sapo của bài viết. Trả None nếu không có / lỗi (không chặn cả luồng ETL)."""
    try:
        html = _get(url)
    except RuntimeError:
        return None
    match = _META_DESC.search(html)
    text = _normalize(unescape(match.group(1))) if match else ""
    return text or None


def _normalize(text: str) -> str:
    # CafeF dùng ngoặc kép cong và khoảng trắng thừa
    text = text.replace("“", '"').replace("”", '"').replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()
