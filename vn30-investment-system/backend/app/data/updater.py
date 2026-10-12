"""Refresh stages, independent source failures, SQLite quality audit and timings."""

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime, timedelta
from time import perf_counter

import pandas as pd

from backend.app.core.config import load_settings
from backend.app.data.contracts import Provenance, ProviderBatch
from backend.app.data.providers import (
    VnstockFundamentalsProvider,
    VnstockNewsProvider,
    VnstockPriceProvider,
    source_url,
)
from backend.app.data.store import (
    _source_name,
    get_earliest_price_date,
    get_latest_price_date,
    latest_financial_fetch,
    mark_price_backfill,
    price_backfill_done,
    record_data_quality_issue,
    save_financial_fetch,
    save_fundamentals,
    save_news,
    save_news_check,
    save_prices,
)
from backend.app.data.validator import validate_fundamentals, validate_news, validate_prices

logger = logging.getLogger(__name__)
FINANCIAL_KINDS = ("income", "balance", "cashflow", "ratio")


class DataUpdater:
    def __init__(self, settings=None):
        self.settings = settings or load_settings()
        source = self.settings.sources["provider_source"]
        if source == "SYNTHETIC":  # demo mode: offline, fictitious tickers, labelled data
            from backend.app.data.demo import (
                DemoFundamentalsProvider,
                DemoNewsProvider,
                DemoPriceProvider,
            )

            self.price_provider = DemoPriceProvider()
            self.fundamentals_provider = DemoFundamentalsProvider()
            self.news_provider = DemoNewsProvider()
            return
        self.price_provider = VnstockPriceProvider(source)
        self.fundamentals_provider = VnstockFundamentalsProvider(source)
        self.news_provider = VnstockNewsProvider(source)

    def _fetch(self, function, *args):
        """Run one provider request with a deadline; persistence stays on this thread.

        A timed-out worker thread cannot be killed, but it only returns data and never
        writes to SQLite, so an abandoned request cannot store late records.
        """
        timeout = self.settings.sources.get("fetch_timeout_seconds")
        if not timeout:
            return function(*args)
        executor = ThreadPoolExecutor(max_workers=1)
        try:
            return executor.submit(function, *args).result(timeout=timeout)
        except FutureTimeout:
            raise TimeoutError("SOURCE_FETCH_TIMEOUT") from None
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _audit(self, issues):
        for issue in issues:
            record_data_quality_issue(issue)
        return len(issues)

    def _financials_unchanged(self, symbol, as_of):
        """Decide per statement whether a download is needed, before downloading anything.

        VCI providers expose ``probe_manifest``: four raw responses (3 statement sections, each
        with quarters and years, plus ratios) give the latest period and SHA-256 of all 8
        statements; a statement is unchanged when both match the last acknowledged probe and
        its stored fetch. A probe hash is acknowledged only after that statement was stored,
        so a failed download is retried next time. Other providers use the single ``probe``
        (quarterly income). Returns (all unchanged, detail).
        """
        source = self.fundamentals_provider.source
        self._statement_decisions = None
        self._pending_probes = {}
        manifest_probe = getattr(self.fundamentals_provider, "probe_manifest", None)
        if callable(manifest_probe):

            def unchanged(name, latest, digest):
                period, kind = name.split("_", 1)
                previous = latest_financial_fetch(symbol, "probe_" + kind, period, source)
                checked = latest_financial_fetch(symbol, kind, period, source)
                return bool(
                    previous is not None
                    and checked is not None
                    and previous.payload_sha256 == digest
                    and checked.unit_metadata.get("latest_period") == latest
                )

            # Sentinel (sources-1.6.0): within ``financial_full_check_hours`` of a full check
            # of all eight statements, one request (ratio table, derived from all three
            # statements) stands for the symbol; any change there triggers the full check.
            full_hours = self.settings.sources.get("financial_full_check_hours", 0)
            full_due = full_hours <= 0 or any(
                (fetch := latest_financial_fetch(symbol, "probe_" + kind, period, source)) is None
                or (datetime.now(UTC) - _aware(fetch.fetched_at)).total_seconds()
                >= full_hours * 3600
                for period in ("quarter", "year")
                for kind in FINANCIAL_KINDS
            )
            mode = "FULL"
            if not full_due:
                manifest = self._fetch(manifest_probe, symbol, ("ratio",))
                if all(unchanged(n, *v) for n, v in manifest.items()):
                    mode = "SENTINEL"
                    manifest = {
                        **{f"{p}_{k}": None for p in ("quarter", "year") for k in FINANCIAL_KINDS},
                        **manifest,
                    }
                else:
                    mode = "SENTINEL_CHANGED_FULL"
                    rest = tuple(k for k in FINANCIAL_KINDS if k != "ratio")
                    manifest = {**self._fetch(manifest_probe, symbol, rest), **manifest}
            else:
                manifest = self._fetch(manifest_probe, symbol)
            decisions = {}
            for name, probed in manifest.items():
                if probed is None:  # covered by the unchanged sentinel, not re-acknowledged
                    decisions[name] = True
                    continue
                latest, digest = probed
                period, kind = name.split("_", 1)
                decisions[name] = unchanged(name, latest, digest)
                provenance = Provenance(
                    _source_name(source),
                    source_url(source, "ratios" if kind == "ratio" else "fundamentals", symbol),
                    datetime.now(UTC),
                    as_of,
                    digest,
                )
                acknowledgement = (ProviderBatch([], provenance, ()), latest)
                if decisions[name]:
                    save_financial_fetch(symbol, "probe_" + kind, period, *acknowledgement)
                else:
                    self._pending_probes[name] = acknowledgement
            self._statement_decisions = decisions
            changed = [name for name, same in decisions.items() if not same]
            probed = {n: v for n, v in manifest.items() if v is not None}
            return not changed, {
                "latest_period": (probed.get("quarter_income") or probed["quarter_ratio"])[0],
                "changed_statements": changed,
                "checked_statements": len(probed),
                "check_mode": mode,
                "source_requests": 1 if mode == "SENTINEL" else len(FINANCIAL_KINDS),
                "reason": "Chỉ tải bảng có kỳ mới/hash đổi hoặc chưa có cache"
                if changed
                else "Bảng tỷ số (lính canh) không đổi trong "
                f"{full_hours} giờ sau lần kiểm tra đủ 8 bảng"
                if mode == "SENTINEL"
                else "Không có kỳ mới, mọi hash không đổi",
            }
        statements = [
            latest_financial_fetch(symbol, kind, period, source)
            for period in ("quarter", "year")
            for kind in FINANCIAL_KINDS
        ]
        previous = latest_financial_fetch(symbol, "probe", "quarter", source)
        latest, digest = self._fetch(self.fundamentals_provider.probe, symbol)
        provenance = Provenance(
            _source_name(source),
            source_url(source, "fundamentals", symbol),
            datetime.now(UTC),
            as_of,
            digest,
        )
        save_financial_fetch(symbol, "probe", "quarter", ProviderBatch([], provenance, ()), latest)
        if previous is None:
            reason = "Chưa có lần kiểm tra trước"
        elif any(s is None for s in statements):
            reason = "Thiếu bảng BCTC đã tải"
        elif previous.payload_sha256 != digest:
            reason = (
                f"Có kỳ mới {latest}"
                if latest != previous.unit_metadata.get("latest_period")
                else "BCTC quý thay đổi (điều chỉnh số liệu)"
            )
        else:
            return True, {"latest_period": latest, "reason": "Không có kỳ mới, hash không đổi"}
        return False, {"latest_period": latest, "reason": reason}

    def _financial_statement(
        self, symbol, kind, fetch, period, as_of, unchanged=False, force=False
    ):
        checked = latest_financial_fetch(symbol, kind, period, self.fundamentals_provider.source)
        cache_hours = self.settings.sources.get("financial_cache_hours", 24)
        if (
            checked is not None
            and not force
            and (
                unchanged
                or (
                    checked.as_of_date == as_of
                    and 0
                    <= (datetime.now(UTC) - checked.fetched_at).total_seconds()
                    < cache_hours * 3600
                )
            )
        ):
            return {
                "records": checked.unit_metadata.get("records", 0),
                "latest_period": checked.unit_metadata.get("latest_period"),
                "quality_issues": 0,
                "cached": True,
                "status": "UNCHANGED" if unchanged else "CACHED",
            }
        frame = self._fetch(fetch, symbol, period)
        if frame is None or frame.empty:
            raise ValueError("SOURCE_RETURNED_NO_DATA")
        frame = frame.copy()
        frame.columns = [str(col[-1] if isinstance(col, tuple) else col) for col in frame.columns]
        if frame.columns.duplicated().any():
            raise ValueError("SOURCE_FINANCIAL_COLUMNS_DUPLICATE")
        frame["statement"] = kind
        digest = hashlib.sha256(
            frame.to_json(orient="split", date_format="iso", force_ascii=False).encode()
        ).hexdigest()
        provenance = Provenance(
            _source_name(self.fundamentals_provider.source),
            source_url(
                self.fundamentals_provider.source,
                "ratios" if kind == "ratio" else "fundamentals",
                symbol,
            ),
            datetime.now(UTC),
            as_of,
            digest,
        )
        batch = ProviderBatch(
            frame.to_dict("records"),
            provenance,
            ("SOURCE_ENDPOINT_GROUP", "SOURCE_UNITS_NOT_VERIFIED", "PUBLICATION_NOT_VERIFIED"),
        )
        count = self._audit(validate_fundamentals(frame, symbol, self.settings))
        save_fundamentals(symbol, batch)
        latest_period = _latest_period(frame, period)
        count += self._audit(
            stale_period_issues(symbol, kind, period, latest_period, as_of, self.settings)
        )
        save_financial_fetch(symbol, kind, period, batch, latest_period)
        acknowledgement = getattr(self, "_pending_probes", {}).pop(f"{period}_{kind}", None)
        if acknowledgement is not None:
            save_financial_fetch(symbol, "probe_" + kind, period, *acknowledgement)
        return {
            "records": len(frame),
            "quality_issues": count,
            "latest_period": latest_period,
            "cached": False,
        }

    def refresh_all(self, symbols, as_of_date):
        """Refresh symbols under the cross-process single-writer lease."""
        from backend.app.data import store
        from backend.app.db.locks import writer_lease

        with writer_lease(store.engine) as lease:
            results = []
            total_started = perf_counter()
            for symbol in symbols:
                lease.heartbeat()
                results.append(self.refresh_symbol(symbol, as_of_date))
            return {
                "symbols": results,
                "as_of_date": as_of_date.isoformat(),
                "duration_seconds": round(perf_counter() - total_started, 4),
            }

    def refresh_symbol(self, symbol, as_of_date):
        """Fetch every stage for one symbol; a failed stage never stops the others."""
        result = {"symbol": symbol, "stages": {}, "timing": {}, "details": {}}
        source = getattr(self.price_provider, "source", self.settings.sources["provider_source"])
        latest = get_latest_price_date(symbol, source=source)
        earliest = get_earliest_price_date(symbol, source=source)
        history_start = as_of_date - timedelta(
            days=self.settings.sources.get("price_history_days", 730)
        )
        # Re-fetch the last session: an intraday bar may later receive its closing price.
        start = latest if latest else history_start
        # One-time backfill when the configured history grew (e.g. for backtests).
        backfill = (
            (history_start, earliest - timedelta(days=1))
            if earliest is not None
            and (earliest - history_start).days > 7
            and not price_backfill_done(symbol, source, history_start)
            else None
        )

        def prices(symbol=symbol, start=start, backfill=backfill, source=source):
            # Newest range first: a slow backfill must not delay today's bars.
            records, count = 0, 0
            ranges = [(start, as_of_date, False)]
            if backfill:
                ranges.append((*backfill, True))
            for first, last, is_backfill in ranges:
                if first > last:
                    continue
                try:
                    batch = self._fetch(self.price_provider.prices, symbol, first, last)
                except ValueError as exc:
                    # Bars already exist from ``earliest`` on, so an empty older range means
                    # the stock was not listed yet (e.g. TCX listed 2025-10-21).
                    if not (is_backfill and _no_data_error(exc)):
                        raise
                    mark_price_backfill(symbol, source, first, 0, note="NO_DATA_BEFORE_LISTING")
                    continue
                count += self._audit(
                    validate_prices(pd.DataFrame(batch.records), symbol, self.settings)
                )
                save_prices(symbol, batch)
                records += len(batch.records)
                if is_backfill:
                    mark_price_backfill(symbol, source, first, len(batch.records))
            return {"records": records, "quality_issues": count}

        def news(symbol=symbol):
            window = self.settings.data_requirements["news_window_days"]
            batch = self._fetch(
                self.news_provider.news,
                symbol,
                datetime.combine(as_of_date - timedelta(days=window), datetime.min.time(), UTC),
                datetime.combine(as_of_date, datetime.max.time(), UTC),
            )
            count = self._audit(validate_news(pd.DataFrame(batch.records), symbol, self.settings))
            save_news(batch, symbol)
            no_news = "NO_NEWS_IN_WINDOW" in batch.warnings
            # Record the successful check so scoring can tell NO_NEWS from a failure.
            save_news_check(symbol, batch, "NO_NEWS" if no_news else "OK")
            return {
                "records": len(batch.records),
                "quality_issues": count,
                "status": "NO_NEWS" if no_news else "OK",
            }

        probe = {"unchanged": False, "ok": False}
        self._statement_decisions = None

        def financial_probe(symbol=symbol):
            try:
                probe["unchanged"], detail = self._financials_unchanged(symbol, as_of_date)
                probe["ok"] = True
            except Exception as exc:
                # Source unreachable: statements fall back to the same-day cache rule, never a
                # forced re-download (12/10: 8 x 32 s timeouts per symbol during a VCI outage).
                return {
                    "status": "PROBE_FAILED_" + type(exc).__name__,
                    "reason": "Không kiểm tra được kỳ mới: dùng cache trong ngày nếu có",
                }
            return {**detail, "status": "UNCHANGED" if probe["unchanged"] else "CHANGED"}

        def unchanged_statement(name: str) -> bool:
            if self._statement_decisions is not None:
                return self._statement_decisions.get(name, False)
            return probe["unchanged"]

        tasks = {"prices": prices, "news": news, "financial_probe": financial_probe}
        for period in ("quarter", "year"):
            for kind, fetch in (
                ("income", self.fundamentals_provider.income_statement),
                ("balance", self.fundamentals_provider.balance_sheet),
                ("cashflow", self.fundamentals_provider.cash_flow),
                ("ratio", self.fundamentals_provider.ratio),
            ):
                tasks[f"fundamentals_{period}_{kind}"] = (
                    lambda symbol=symbol, kind=kind, fetch=fetch, period=period: (
                        self._financial_statement(
                            symbol,
                            kind,
                            fetch,
                            period,
                            as_of_date,
                            unchanged_statement(f"{period}_{kind}"),
                            # Only a successful probe that saw a change forces a download.
                            force=probe["ok"] and not unchanged_statement(f"{period}_{kind}"),
                        )
                    )
                )
        for name, task in tasks.items():
            started = perf_counter()
            try:
                result["details"][name] = task()
                result["stages"][name] = "OK"
            except Exception as exc:
                result["stages"][name] = "FETCH_FAILED_" + type(exc).__name__
                logger.warning("Refresh %s %s failed (%s)", symbol, name, type(exc).__name__)
            finally:
                result["timing"][name] = round(perf_counter() - started, 4)
        financial_states = [
            status for name, status in result["stages"].items() if name.startswith("fundamentals_")
        ]
        result["stages"]["fundamentals"] = (
            "OK"
            if all(status == "OK" for status in financial_states)
            else "PARTIAL_SOURCE_FAILURE"
            if any(status == "OK" for status in financial_states)
            else "FETCH_FAILED"
        )
        started = perf_counter()
        try:
            from backend.app.data import store
            from backend.app.data.quality import run_checks

            source = _source_name(self.fundamentals_provider.source)
            issues, facts = run_checks(store.engine, symbol, source, self.settings)
            codes = [i.code for i in issues]  # read before commit detaches the rows
            self._audit(issues)
            result["details"]["quality"] = {**facts, "issues": codes}
            result["stages"]["quality"] = "OK"
        except Exception as exc:
            result["stages"]["quality"] = "CHECK_FAILED_" + type(exc).__name__
        finally:
            result["timing"]["quality"] = round(perf_counter() - started, 4)
        return result


def _aware(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; stored values are UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def period_end(label: str | None):
    """Map '2026-Q2' or '2025' to the fiscal period end date."""
    import calendar
    import re
    from datetime import date

    if not label:
        return None
    match = re.fullmatch(r"(\d{4})(?:-Q([1-4]))?", str(label))
    if match is None:
        return None
    year = int(match.group(1))
    month = int(match.group(2)) * 3 if match.group(2) else 12
    return date(year, month, calendar.monthrange(year, month)[1])


def stale_period_issues(symbol, kind, period, latest_period, as_of, settings):
    """Flag a fetch whose newest fiscal period is too old (e.g. SDK returning 2018 ratios)."""
    from backend.app.data.validator import _issue

    end = period_end(latest_period)
    lag = settings.data_requirements[
        "quarter_publication_lag_days" if period == "quarter" else "annual_publication_lag_days"
    ]
    limit = settings.data_requirements["fundamental_stale_days"] + (365 if period == "year" else 0)
    if end is None:
        return [
            _issue(symbol, as_of, "FA_PERIOD_UNKNOWN", f"{period}/{kind}: no fiscal period", "HIGH")
        ]
    if (as_of - end).days > limit + lag:
        return [
            _issue(
                symbol,
                as_of,
                "FA_PERIOD_STALE",
                f"{period}/{kind}: latest period {latest_period} is older than "
                f"{limit + lag} days at {as_of}",
                "HIGH",
            )
        ]
    return []


def _no_data_error(exc):
    """vnstock raises ValueError('Không tìm thấy dữ liệu…') for a range with no bars."""
    return "Không tìm thấy dữ liệu" in str(exc)


def _latest_period(frame, period):
    """Period metadata is derived from explicit fiscal labels, never from fetch date."""
    import re

    pattern = r"\d{4}-Q[1-4]" if period == "quarter" else r"\d{4}"
    columns = [str(c) for c in frame.columns if re.fullmatch(pattern, str(c))]
    if columns:
        return max(columns)
    year_name = next((name for name in ("yearReport", "year") if name in frame), None)
    if year_name is None:
        return None
    years = pd.to_numeric(frame[year_name], errors="coerce")
    if period == "year":
        return str(int(years.max())) if years.notna().any() else None
    quarter_name = next((name for name in ("lengthReport", "quarter") if name in frame), None)
    if quarter_name is None:
        return None
    quarters = pd.to_numeric(frame[quarter_name], errors="coerce")
    rows = [
        (int(y), int(q))
        for y, q in zip(years, quarters, strict=True)
        if pd.notna(y) and pd.notna(q) and 1 <= q <= 4
    ]
    return f"{max(rows)[0]}-Q{max(rows)[1]}" if rows else None
