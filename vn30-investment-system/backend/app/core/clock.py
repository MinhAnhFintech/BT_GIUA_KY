"""The one place that reads the wall clock for "what is known now" decisions.

The analysis cutoff, the chart cap and "today" depend on the current time (a session is
incomplete before the close). Tests freeze time by monkeypatching ``now_utc`` (fake clock);
production never overrides it.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def now_utc() -> datetime:
    """Current time, timezone-aware UTC."""
    return datetime.now(UTC)


def now_vn() -> datetime:
    """Current time in Vietnam (exchange time)."""
    return now_utc().astimezone(VN)


def today_vn() -> date:
    """Current calendar day in Vietnam."""
    return now_vn().date()
