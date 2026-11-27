"""Plant calendar rules: timezone, working day and the monthly incentive cycle.

The cycle runs from the 24th at 8:00 PM (plant time) to the next month's 24th
at 8:00 PM, so it is shown to people as "25th - 24th".
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

PLANT_TZ = ZoneInfo("Asia/Colombo")
ROLLOVER_DAY = 24
ROLLOVER_HOUR = 20


def to_plant(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("Naive datetime not allowed; use timezone-aware values.")
    return dt.astimezone(PLANT_TZ)


def plant_day(dt: datetime) -> date:
    """The working day a timestamp belongs to, in plant time (not UTC)."""
    return to_plant(dt).date()


def _add_months(dt: datetime, months: int) -> datetime:
    total = dt.year * 12 + (dt.month - 1) + months
    return dt.replace(year=total // 12, month=total % 12 + 1)


def cycle_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Return (start, end) of the cycle that contains `now`. start <= now < end."""
    local = to_plant(now)
    boundary = local.replace(
        day=ROLLOVER_DAY, hour=ROLLOVER_HOUR, minute=0, second=0, microsecond=0
    )
    start = boundary if local >= boundary else _add_months(boundary, -1)
    return start, _add_months(start, 1)


def cycle_label(now: datetime) -> str:
    start, end = cycle_bounds(now)
    first_day = (start + timedelta(hours=4)).date()  # 8 PM + 4h -> the 25th
    last_day = end.date()
    return f"{first_day:%d %b %Y} - {last_day:%d %b %Y}"