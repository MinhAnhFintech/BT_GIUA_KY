"""Verified Vnstock v4 KBS calls, process-only credentials and explicit provenance."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from datetime import UTC, date, datetime
from functools import lru_cache

import pandas as pd
from dotenv import load_dotenv

from backend.app.core.config import PROJECT_ROOT, load_settings
from backend.app.data.contracts import Provenance, ProviderBatch

logger = logging.getLogger(__name__)
VCI_BASE = "https://trading.vietcap.com.vn/api"
VCI_FINANCIAL_BASE = "https://iq.vietcap.com.vn/api/iq-insight-service"
KBS_BASE = "https://kbbuddywts.kbsec.com.vn/iis-server/investment"


def source_url(source: str, kind: str, symbol: str | None = None) -> str:
    """Build a source-specific public endpoint URL without request secrets."""
    normalized = source.upper()
    if normalized.startswith("SYNTHETIC"):
        return f"synthetic://{kind}/{symbol or ''}"
    if normalized == "VCI":
        if kind == "prices":
            return f"{VCI_BASE}/chart/OHLCChart/gap-chart"
        if kind == "fundamentals":
            return f"{VCI_FINANCIAL_BASE}/v1/company/{symbol}/financial-statement"
        if kind == "ratios":
            return f"{VCI_FINANCIAL_BASE}/v1/company/{symbol}/statistics-financial"
        if kind == "news":
            return f"{VCI_FINANCIAL_BASE}/v1/news?ticker={symbol}"
        return f"{VCI_BASE}/stock-list"
    if normalized == "KBS":
        if kind == "prices":
            return f"{KBS_BASE}/stocks/{symbol}/data_day"
        if kind == "fundamentals":
            return f"{KBS_BASE}/stock/finance-info"
        if kind == "news":
            return f"{KBS_BASE}/stockinfo/news/{symbol}"
        return f"{KBS_BASE}/market/index/stock/VN30"
    raise ValueError("UNSUPPORTED_PROVIDER_SOURCE")


def prepare_sdk() -> None:
    """Load user-owned .env into memory before importing SDK; never register/save keys."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    os.environ["VNSTOCK_DISABLE_AGENT_SETUP"] = "1"
    os.environ["VNSTOCK_AGENT_TARGETS"] = "none"


def batch(frame: pd.DataFrame, source: str, url: str, as_of: date) -> ProviderBatch:
    """Do not infer monetary units or publication dates from provider labels."""
    if frame is None or frame.empty:
        raise ValueError("SOURCE_RETURNED_NO_DATA")
    digest = hashlib.sha256(
        frame.to_json(orient="split", date_format="iso", force_ascii=False).encode()
    ).hexdigest()
    return ProviderBatch(
        frame.to_dict("records"),
        Provenance(f"vnstock/{source.upper()}", url, datetime.now(UTC), as_of, digest),
        ("SOURCE_UNITS_NOT_VERIFIED",),
    )


_RATE_LOCK = threading.Lock()
_LAST_START = [float("-inf")]


def rate_limit(interval: float) -> float:
    """Space the *starts* of source requests at least ``interval`` apart, process-wide.

    The old pause slept a fixed interval on top of each request's own latency (12/10:
    ~270 of 600 s of a refresh were sleep); with ~1.7 s latency no sleep is needed to stay
    under the cap. Returns the seconds slept.
    """
    with _RATE_LOCK:
        now = time.perf_counter()  # high resolution; monotonic() ticks ~15.6 ms on Windows
        delay = max(0.0, _LAST_START[0] + interval - now)
        if delay:
            time.sleep(delay)
        _LAST_START[0] = now + delay
        return delay


class BaseProvider:
    def __init__(self, source: str | None = None):
        settings = load_settings().sources
        self.source = source or settings["provider_source"]
        self.delay = settings["request_interval_seconds"]
        self.base = settings["provider_base_url"]

    def wait(self) -> None:
        prepare_sdk()
        rate_limit(self.delay)


class VnstockPriceProvider(BaseProvider):
    def prices(self, symbol: str, start: date, end: date) -> ProviderBatch:
        """Use the method-form equity API confirmed against installed SDK."""
        self.wait()
        from vnstock import Market

        frame = (
            Market()
            .equity(symbol)
            .ohlcv(
                start=start.isoformat(),
                end=end.isoformat(),
                count=(end - start).days + 1,
                source=self.source,
            )
        )
        if frame is None or frame.empty or "time" not in frame:
            raise ValueError("SOURCE_RETURNED_NO_DATED_PRICES")
        dates = pd.to_datetime(frame["time"], errors="coerce").dt.date
        frame = frame.loc[dates.notna() & (dates >= start) & (dates <= end)].copy()
        return batch(frame, self.source, source_url(self.source, "prices", symbol), end)


def _select_vci_periods(raw, period, limit):
    """VCI quarter=5 is an annual ratio, while quarter=1..4 are quarterly vintages."""
    if raw is None or raw.empty:
        return pd.DataFrame()
    frame = raw.copy()
    year_name = next((n for n in ("year", "yearReport") if n in frame), None)
    quarter_name = next((n for n in ("quarter", "lengthReport") if n in frame), None)
    if year_name is None:
        raise ValueError("SOURCE_FINANCIAL_PERIOD_SCHEMA_INVALID")
    frame["_fiscal_year"] = pd.to_numeric(frame[year_name], errors="coerce")
    frame["_fiscal_quarter"] = (
        pd.to_numeric(frame[quarter_name], errors="coerce")
        if quarter_name is not None
        else (5 if period == "year" else None)
    )
    if period == "quarter":
        frame = frame.loc[frame._fiscal_quarter.between(1, 4)]
    else:
        frame = frame.loc[~frame._fiscal_quarter.between(1, 4)]
    frame = frame.dropna(subset=["_fiscal_year"])
    if frame.duplicated(["_fiscal_year", "_fiscal_quarter"]).any():
        raise ValueError("SOURCE_FINANCIAL_PERIOD_DUPLICATE")
    # The raw response is oldest-first (2018 → now); SDK head(limit) therefore kept 2018.
    # Sort newest-first explicitly so the most recent fiscal periods are always kept.
    return (
        frame.sort_values(["_fiscal_year", "_fiscal_quarter"], ascending=False)
        .head(limit)
        .drop(columns=["_fiscal_year", "_fiscal_quarter"])
    )


def _vci_ratio_units(frame: pd.DataFrame, sources: dict) -> pd.DataFrame:
    """Tag each VCI ratio row with its configured unit; drop period metadata rows.

    SDK labels such as "ROE (%)" are not units: VCI returns fractions (0.179 = 17.9%).
    """
    units = {
        field: unit
        for unit, fields in sources.get("vci_ratio_units", {}).items()
        for field in fields
    }
    metadata = set(sources.get("vci_ratio_metadata_fields", []))
    output = frame.loc[~frame["item_id"].isin(metadata)].copy()
    output["unit"] = output["item_id"].map(units).fillna("SOURCE_NATIVE_UNVERIFIED")
    return output


@lru_cache(maxsize=1)
def _vci_finance_class():
    """vnstock's VCI Finance, minus per-call overhead measured on 2026-10-12.

    Each ``Finance(...)`` made 4 HTTP requests per statement: a handshake, the whole ICB
    listing (to find the company type), the report and the metrics dictionary. Here the
    listing is read once per process and the metrics dictionary once per instance; one
    instance (one handshake) serves all statements of a symbol in a refresh.
    """
    from vnstock.explorer.vci.financial import Finance

    class SessionFinance(Finance):
        company_types: dict[str, str] | None = None
        instances: dict[str, tuple[object, float]] = {}

        def _get_company_type(self) -> str:
            if SessionFinance.company_types is None:
                from vnstock.explorer.vci.listing import Listing

                try:
                    listing = Listing(random_agent=False, show_log=False).symbols_by_industries()
                    level4 = listing[listing["icb_level"] == 4] if not listing.empty else listing
                    SessionFinance.company_types = dict(
                        zip(level4.get("symbol", []), level4.get("com_type_code", []), strict=False)
                    )
                except Exception:  # noqa: BLE001
                    # Observed 12/10: the listing timed out (30 s) for every symbol. Remember
                    # the failure for this process and use the configured sector instead.
                    SessionFinance.company_types = {}
            if self.symbol in SessionFinance.company_types:
                return SessionFinance.company_types[self.symbol]
            sector = {s.symbol: s.sector for s in load_settings().universe.selected}.get(
                self.symbol
            )
            return {"banking": "NH", "securities": "CK"}.get(sector, "CT")  # SDK default: CT

        def _get_ratio_dict(self, *args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            cache = self.__dict__.setdefault("_ratio_dicts", {})
            if key not in cache:
                cache[key] = super()._get_ratio_dict(*args, **kwargs)
            return cache[key]

    return SessionFinance


class VnstockFundamentalsProvider(BaseProvider):
    def __init__(self, source: str | None = None):
        super().__init__(source)
        self._finance: dict[str, object] = {}  # one SDK session per symbol, per refresh
        self._raw_reports: dict[tuple[str, str, str], pd.DataFrame] = {}

    def probe_manifest(
        self, symbol: str, kinds: tuple[str, ...] = ("income", "balance", "cashflow", "ratio")
    ) -> dict[str, tuple[str | None, str]]:
        """Four source checks cover eight statements, including revisions outside income.

        Reuse the responses for changed statements. The source has no reliable lightweight
        revision metadata, so compare raw response hashes rather than assume unchanged.
        ``kinds`` limits the check (the ratio table alone is the per-symbol sentinel between
        full checks); responses of earlier calls in the same refresh are kept for reuse.
        """
        prepare_sdk()
        from vnstock.explorer.vci import financial

        if self.source.upper() != "VCI":
            raise NotImplementedError("MANIFEST_ONLY_FOR_VCI")
        if not any(key[0] == symbol for key in self._raw_reports):
            self._raw_reports = {}
        manifest = {}
        finance = self._vci(symbol)
        sections = {
            "income": "INCOME_STATEMENT",
            "balance": "BALANCE_SHEET",
            "cashflow": "CASH_FLOW",
            "ratio": "RATIO",
        }
        for kind, section in sections.items():
            if kind not in kinds:
                continue
            self.wait()
            response = financial.client.send_request(
                url=f"{finance.base_url}/v1/company/{symbol}/"
                + ("statistics-financial" if kind == "ratio" else "financial-statement"),
                headers=finance.headers,
                method="GET",
                params={} if kind == "ratio" else {"section": section},
                payload=None,
                show_log=False,
            )
            data = response.get("data")
            if data is None:
                raise ValueError("SOURCE_RETURNED_NO_FINANCIAL_DATA")
            report_type = {
                "income": "income_statement",
                "balance": "balance_sheet",
                "cashflow": "cash_flow",
                "ratio": "ratio",
            }[kind]
            for period, field in (("quarter", "quarters"), ("year", "years")):
                raw = pd.DataFrame(data if kind == "ratio" else data.get(field, []))
                selected = _select_vci_periods(raw, period, self._limit(period))
                if selected.empty:
                    raise ValueError("SOURCE_RETURNED_NO_FINANCIAL_PERIODS")
                self._raw_reports[symbol, report_type, period] = selected
                year_name = next(n for n in ("year", "yearReport") if n in selected)
                quarter_name = next((n for n in ("quarter", "lengthReport") if n in selected), None)
                top = selected.iloc[0]
                latest = str(int(top[year_name]))
                if period == "quarter" and quarter_name:
                    latest += f"-Q{int(top[quarter_name])}"
                # Column/row order differences are transport noise, not content revisions.
                canonical = selected.reindex(sorted(selected.columns), axis=1).reset_index(
                    drop=True
                )
                digest = hashlib.sha256(
                    canonical.to_json(orient="split", date_format="iso", force_ascii=False).encode()
                ).hexdigest()
                manifest[f"{period}_{kind}"] = latest, digest
        return manifest

    def _vci(self, symbol: str):
        if symbol not in self._finance:
            finance_class = _vci_finance_class()
            now = time.monotonic()
            ttl = load_settings().sources.get("financial_session_cache_seconds", 3600)
            existing = finance_class.instances.get(symbol)
            if existing is None or now - existing[1] >= ttl:
                existing = finance_class(symbol=symbol, show_log=False), now
                finance_class.instances[symbol] = existing
            self._finance = {symbol: existing[0]}
        return self._finance[symbol]

    def _limit(self, period: str) -> int:
        settings = load_settings()
        limit = settings.sources["financial_period_limit"]
        if period == "quarter":
            limit = max(limit, settings.data_requirements["valuation_history_quarters"])
        return limit

    def probe(self, symbol: str) -> tuple[str | None, str]:
        """(latest quarter, sha256) of the raw quarterly income statement: one request that
        tells whether a new period was published or a past one revised."""
        if self.source.upper() != "VCI":
            raise NotImplementedError("PROBE_ONLY_FOR_VCI")
        self.wait()
        raw = self._vci(symbol)._get_report(
            report_type="income_statement", period="quarter", mode="raw", limit=10000
        )
        selected = _select_vci_periods(raw, "quarter", self._limit("quarter"))
        if selected.empty:
            raise ValueError("SOURCE_RETURNED_NO_FINANCIAL_PERIODS")
        digest = hashlib.sha256(
            selected.to_json(orient="split", date_format="iso", force_ascii=False).encode()
        ).hexdigest()
        year = next(n for n in ("year", "yearReport") if n in selected)
        quarter = next((n for n in ("quarter", "lengthReport") if n in selected), None)
        top = selected.iloc[0]
        latest = f"{int(top[year])}-Q{int(top[quarter])}" if quarter else None
        return latest, digest

    def _fetch(self, symbol: str, period: str, kind: str) -> pd.DataFrame:
        from vnstock import Fundamental

        settings = load_settings()
        limit = self._limit(period)
        if self.source.upper() == "VCI":
            # v4.0.9 public methods silently discard limit and ratios take oldest head(4).
            # Fetch the raw response first so selection and missing-value policy stay explicit.
            finance = self._vci(symbol)
            report_type = "ratio" if kind == "ratios" else kind
            selected = self._raw_reports.get((symbol, report_type, period))
            if selected is None:
                self.wait()
                raw = finance._get_report(
                    report_type=report_type, period=period, mode="raw", limit=10000
                )
                selected = _select_vci_periods(raw, period, limit)
            if selected.empty:
                raise ValueError("SOURCE_RETURNED_NO_FINANCIAL_PERIODS")
            frame = finance._ratio_mapping(
                report_df=selected, lang="en", period_type=period, report_type=report_type
            )
            if "item_id" not in frame:
                raise ValueError("SOURCE_FINANCIAL_MAPPING_FAILED")
            # Missing values remain missing; units come from verified config, never labels.
            if report_type == "ratio":
                return _vci_ratio_units(frame, settings.sources)
            frame["unit"] = settings.sources.get("vci_statement_unit", "SOURCE_NATIVE_UNVERIFIED")
            return frame
        self.wait()
        domain = Fundamental().equity(symbol)
        return getattr(domain, kind)(
            period=period,
            source=self.source,
            limit=limit,
        )

    def balance_sheet(self, symbol: str, period: str = "quarter") -> pd.DataFrame:
        return self._fetch(symbol, period, "balance_sheet")

    def income_statement(self, symbol: str, period: str = "quarter") -> pd.DataFrame:
        return self._fetch(symbol, period, "income_statement")

    def cash_flow(self, symbol: str, period: str = "quarter") -> pd.DataFrame:
        return self._fetch(symbol, period, "cash_flow")

    def ratio(self, symbol: str, period: str = "quarter") -> pd.DataFrame:
        return self._fetch(symbol, period, "ratios")

    def fundamentals(self, symbol: str, period: str = "quarter") -> ProviderBatch:
        """Retain each statement's identity; errors propagate to independent refresh stages."""
        frames = []
        for kind, fetch in [
            ("income", self.income_statement),
            ("balance", self.balance_sheet),
            ("cashflow", self.cash_flow),
            ("ratio", self.ratio),
        ]:
            frame = fetch(symbol, period)
            if frame is not None and not frame.empty:
                frame = frame.copy()
                frame["statement"] = kind
                frames.append(frame)
        frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        return batch(
            frame,
            self.source,
            source_url(self.source, "fundamentals", symbol),
            datetime.now(UTC).date(),
        )


class VnstockNewsProvider(BaseProvider):
    def news(
        self, symbol: str, start: datetime | None = None, end: datetime | None = None
    ) -> ProviderBatch:
        self.wait()
        from vnstock import Reference

        frame = Reference().company(symbol).news(source=self.source)
        if frame is not None and not frame.empty:
            # VCI names its timestamp public_date and link news_source_link.
            # Strip article bodies before passing records to the cache contract.
            frame = _news_metadata(frame)
            timestamps = pd.to_datetime(frame["published_at"], errors="coerce")
            if timestamps.dt.tz is None:
                timestamps = timestamps.dt.tz_localize("Asia/Ho_Chi_Minh")
            timestamps = timestamps.dt.tz_convert("UTC")
            valid = timestamps.notna()
            within = pd.Series(True, index=frame.index)
            if start is not None:
                within &= timestamps >= pd.Timestamp(start)
            if end is not None:
                within &= timestamps <= pd.Timestamp(end)
            frame = frame.loc[~valid | within].copy()
        url = source_url(self.source, "news", symbol)
        as_of = end.date() if end else datetime.now(UTC).date()
        if frame is None or frame.empty:
            # The source answered and had nothing in the window: NO_NEWS, not a failure.
            return ProviderBatch(
                [],
                Provenance(
                    f"vnstock/{self.source.upper()}",
                    url,
                    datetime.now(UTC),
                    as_of,
                    hashlib.sha256(f"no-news:{symbol}:{as_of}".encode()).hexdigest(),
                ),
                ("NO_NEWS_IN_WINDOW",),
            )
        return batch(frame, self.source, url, as_of)


def _news_metadata(frame):
    aliases = {
        "title": ("title", "news_title", "newsTitle"),
        "url": ("url", "news_url", "newsUrl", "news_source_link"),
        "published_at": (
            "published_at",
            "public_date",
            "publishDate",
            "publish_time",
            "publishTime",
            "pubDate",
        ),
    }
    output = pd.DataFrame(index=frame.index)
    for target, candidates in aliases.items():
        column = next((name for name in candidates if name in frame), None)
        output[target] = frame[column] if column is not None else None
    return output


class VnstockUniverseProvider(BaseProvider):
    def members(self, as_of: date | None = None) -> list[str]:
        """Reject historical lookup through a current-only endpoint."""
        from zoneinfo import ZoneInfo

        observed = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        if as_of is not None and as_of != observed:
            raise ValueError("HISTORICAL_MEMBERSHIP_NOT_AVAILABLE")
        self.wait()
        from vnstock import Reference

        frame = Reference().equity.list_by_group("VN30", source=self.source)
        symbols = (
            frame["symbol"].astype(str).tolist()
            if isinstance(frame, pd.DataFrame)
            else frame.astype(str).tolist()
        )
        if len(set(symbols)) != 30:
            raise ValueError("INVALID_VN30_SCHEMA")
        return symbols

    def company_overview(self, symbol: str) -> pd.DataFrame:
        self.wait()
        from vnstock import Reference

        return Reference().company(symbol).info(source=self.source)
