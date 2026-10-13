"""Lớp Extract cho kho tài liệu PDF của doanh nghiệp trên CafeF (trang "Tài liệu" của từng mã).

Endpoint JSON `FileBCTC.ashx?Symbol=&Type=` trả danh sách file theo nhóm:
    Type=1  Báo cáo tài chính (quý / bán niên / năm, hợp nhất / công ty mẹ, đã kiểm toán / soát xét)
    Type=3  Báo cáo thường niên, Bản điều lệ, Bản cáo bạch
    Type=4  Nghị quyết HĐQT / ĐHĐCĐ
    Type=5  Báo cáo tình hình quản trị công ty
(Type=2, 6 hiện trả lỗi phía CafeF.)

Một số link trỏ sai máy chủ CDN (cafefnew vs cafef1) -> khi tải thử lần lượt các host.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests

from app.services.news_client import HEADERS, _get

logger = logging.getLogger(__name__)

CATALOG_URL = "https://cafef.vn/du-lieu/Ajax/PageNew/FileBCTC.ashx"
CATALOG_TYPES = (1, 3, 4, 5)
CDN_HOSTS = ("cafef1.mediacdn.vn", "cafefnew.mediacdn.vn", "cafef.mediacdn.vn")
MAX_PDF_BYTES = 80 * 1024 * 1024


class Category:
    FINANCIAL_STATEMENT = "FINANCIAL_STATEMENT"
    ANNUAL_REPORT = "ANNUAL_REPORT"
    RESOLUTION_AGM = "RESOLUTION_AGM"
    RESOLUTION_BOD = "RESOLUTION_BOD"
    GOVERNANCE_REPORT = "GOVERNANCE_REPORT"
    CHARTER = "CHARTER"
    PROSPECTUS = "PROSPECTUS"
    OTHER = "OTHER"


@dataclass
class DocumentItem:
    category: str
    title: str
    url: str
    period: str | None  # "Q2/2026", "6T/2026", "2025"; None với nghị quyết (chỉ có ngày)
    year: int | None
    quarter: int | None  # 1-4 quý, 0 = cả năm, 6 = bán niên
    consolidated: bool | None  # True hợp nhất, False công ty mẹ / riêng, None không ghi
    assurance: str | None  # "AUDITED" | "REVIEWED" | None
    published_on: date | None


def classify(title: str, group: int) -> str:
    t = title.lower()
    if group == 1 or "báo cáo tài chính" in t:
        return Category.FINANCIAL_STATEMENT
    if "thường niên" in t and "đại hội" not in t:
        return Category.ANNUAL_REPORT
    if "điều lệ" in t:
        return Category.CHARTER
    if "cáo bạch" in t:
        return Category.PROSPECTUS
    if "đại hội" in t or "đhđcđ" in t:
        return Category.RESOLUTION_AGM
    if "nghị quyết" in t or "hội đồng quản trị" in t:
        return Category.RESOLUTION_BOD
    if "quản trị công ty" in t:
        return Category.GOVERNANCE_REPORT
    return Category.OTHER


def parse_item(raw: dict, group: int) -> DocumentItem | None:
    title = re.sub(r"\s+", " ", str(raw.get("Name") or "")).strip()
    url = str(raw.get("Link") or "").strip()
    if not title or not url.lower().split("?")[0].endswith(".pdf"):
        return None
    t = title.lower()
    time_label = str(raw.get("Time") or "")
    year = int(raw["Year"]) if raw.get("Year") else None
    quarter: int | None = None
    published: date | None = None
    period: str | None = None

    if m := re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", time_label):  # nghị quyết: "31-07-2026"
        published = date(int(m[3]), int(m[2]), int(m[1]))
        year = year or published.year
    elif m := re.fullmatch(r"Q([1-4])/(\d{4})", time_label):
        quarter, year = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"CN/(\d{4})", time_label):
        quarter, year = 0, int(m[1])

    if (m := re.search(r"(\d+) tháng", t)) and int(m[1]) == 6:
        quarter = 6  # "6 tháng đầu năm" / bán niên
    elif "bán niên" in t:
        quarter = 6
    if year and quarter is not None:
        period = f"Q{quarter}/{year}" if 1 <= quarter <= 4 else (f"6T/{year}" if quarter == 6 else str(year))

    consolidated = True if "hợp nhất" in t else (False if ("công ty mẹ" in t or "riêng" in t) else None)
    assurance = "AUDITED" if "kiểm toán" in t else ("REVIEWED" if "soát xét" in t else None)
    return DocumentItem(
        category=classify(title, group), title=title, url=url, period=period, year=year, quarter=quarter,
        consolidated=consolidated, assurance=assurance, published_on=published,
    )


def fetch_catalog(ticker: str) -> list[DocumentItem]:
    import json

    items: list[DocumentItem] = []
    seen: set[str] = set()
    for group in CATALOG_TYPES:
        payload = json.loads(_get(CATALOG_URL, Symbol=ticker.lower(), Type=group, Year=0))
        for raw in payload.get("Data") or []:
            item = parse_item(raw, group)
            if item and item.url not in seen:
                seen.add(item.url)
                items.append(item)
    return items


def _host_variants(url: str) -> list[str]:
    parts = urlsplit(url)
    if parts.netloc not in CDN_HOSTS:
        return [url]
    return [url] + [urlunsplit(parts._replace(netloc=h)) for h in CDN_HOSTS if h != parts.netloc]


def download(url: str, target: Path) -> Path:
    """Tải PDF (thử các host CDN của CafeF), kiểm tra chữ ký %PDF và giới hạn dung lượng."""
    if target.exists() and target.stat().st_size > 0:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    last_error = ""
    for candidate in _host_variants(url):
        try:
            with requests.get(candidate, headers=HEADERS, stream=True, timeout=120) as resp:
                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    continue
                tmp = target.with_suffix(".part")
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
                    last_error = "nội dung không phải PDF"
                    continue
            tmp.replace(target)
            logger.info("Tải %s (%.1f MB) <- %s", target.name, size / 1e6, urlsplit(candidate).netloc)
            return target
        except requests.RequestException as exc:
            last_error = str(exc)
    raise RuntimeError(f"Không tải được {url}: {last_error}")
