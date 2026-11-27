from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from app.core.database import SessionLocal
from app.models.setting_model import AppSetting

TZ = ZoneInfo("Asia/Colombo")

# Default rule (used until an admin saves a different one, or if the database cannot be read)
WINDOW_WEEKDAY = 4  # Monday=0 ... Friday=4
WINDOW_START = time(8, 0)
WINDOW_END = time(17, 30)

SETTING_KEY = "edit_window"
CACHE_SECONDS = 5.0

DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_PLURAL = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]


@dataclass(frozen=True)
class EditWindowSettings:
    restricted: bool = True  # False = merchandisers can edit at any time
    days: tuple = (WINDOW_WEEKDAY,)  # Monday=0 ... Sunday=6
    start: time = WINDOW_START
    end: time = WINDOW_END


DEFAULTS = EditWindowSettings()


def now_local() -> datetime:
    return datetime.now(TZ)


def parse_settings(value: dict) -> EditWindowSettings:
    """Builds settings from the stored JSON. Anything invalid falls back to the default."""
    try:
        days = tuple(sorted({int(d) for d in value.get("days", []) if 0 <= int(d) <= 6}))
        start = time.fromisoformat(str(value["start"]))
        end = time.fromisoformat(str(value["end"]))
        if start >= end:
            return DEFAULTS
        return EditWindowSettings(
            restricted=bool(value.get("restricted", True)),
            days=days,
            start=start,
            end=end,
        )
    except Exception:
        return DEFAULTS


def _load_from_db() -> EditWindowSettings:
    db = SessionLocal()
    try:
        row = db.get(AppSetting, SETTING_KEY)
        return parse_settings(row.value) if row else DEFAULTS
    except Exception:
        return DEFAULTS
    finally:
        db.close()


_cache: Optional[tuple] = None  # (loaded_at, settings)


def invalidate_cache() -> None:
    """Call this right after the setting is saved so the new rule applies at once."""
    global _cache
    _cache = None


def get_settings() -> EditWindowSettings:
    """Current rule. Cached for a few seconds so every request does not hit the database."""
    global _cache
    now = _time.monotonic()
    if _cache and now - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    settings = _load_from_db()
    _cache = (now, settings)
    return settings


def is_window_open(
    now: Optional[datetime] = None, cfg: Optional[EditWindowSettings] = None
) -> bool:
    """Is a merchandiser allowed to edit right now? (Admins are never limited.)"""
    cfg = cfg or get_settings()
    if not cfg.restricted:
        return True
    now = (now or now_local()).astimezone(TZ)
    return now.weekday() in cfg.days and cfg.start <= now.time() < cfg.end


def next_window_change(
    now: Optional[datetime] = None, cfg: Optional[EditWindowSettings] = None
) -> Optional[datetime]:
    """When the open/closed state will flip next. None when it never changes."""
    cfg = cfg or get_settings()
    if not cfg.restricted or not cfg.days:
        return None
    now = (now or now_local()).astimezone(TZ)

    if is_window_open(now, cfg):
        return datetime.combine(now.date(), cfg.end, tzinfo=TZ)

    for offset in range(0, 8):
        day = now.date() + timedelta(days=offset)
        if day.weekday() in cfg.days:
            opens = datetime.combine(day, cfg.start, tzinfo=TZ)
            if opens > now:
                return opens
    return None


def _fmt_time(t: time) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def describe_window(cfg: Optional[EditWindowSettings] = None) -> str:
    """Human text, for example 'Fridays 8:00 AM - 5:30 PM'."""
    cfg = cfg or get_settings()
    if not cfg.restricted:
        return "at any time"
    if not cfg.days:
        return "never (no days selected)"
    if len(cfg.days) == 7:
        days = "Every day"
    elif len(cfg.days) == 1:
        days = DAY_PLURAL[cfg.days[0]]
    else:
        days = ", ".join(DAY_SHORT[d] for d in cfg.days)
    return f"{days} {_fmt_time(cfg.start)} - {_fmt_time(cfg.end)}"