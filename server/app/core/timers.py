from datetime import datetime, timezone

import pytz

COLOMBO = pytz.timezone("Asia/Colombo")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_label() -> str:
    """Today's date in Sri Lanka time, like 10-Nov."""
    d = datetime.now(COLOMBO)
    return f"{d.day}-{d.strftime('%b')}"


def fmt_hms(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def close_segment(item, now: datetime) -> None:
    """Adds the segment that is running (or paused) to the totals and clears it."""
    if item.segment_started_at is not None:
        delta = max(0, int((now - _aware(item.segment_started_at)).total_seconds()))
        if item.is_paused:
            item.down_seconds = (item.down_seconds or 0) + delta
        else:
            item.work_seconds = (item.work_seconds or 0) + delta
    item.segment_started_at = None
    item.is_paused = False


def apply_status(item, new_status: str, now: datetime) -> None:
    """Moves a style to Pending / Ongoing / Completed and updates every timer."""
    if new_status == "Completed":
        close_segment(item, now)
        if item.started_at is None:
            item.started_at = now
        item.ended_at = now
        item.actual_sample_finished_date = today_label()

    elif new_status == "Pending":
        # Everything about the work is reset.
        item.started_at = None
        item.ended_at = None
        item.segment_started_at = None
        item.is_paused = False
        item.work_seconds = 0
        item.down_seconds = 0
        item.actual_sample_finished_date = None

    elif new_status == "Ongoing":
        if item.started_at is None:
            item.started_at = now
        item.ended_at = None
        item.actual_sample_finished_date = None
        if item.segment_started_at is None:
            item.segment_started_at = now
            item.is_paused = False

    item.status = new_status


def toggle_pause(item, now: datetime) -> bool:
    """Pauses a running style (downtime starts) or resumes a paused one.
    Returns True when the style is now paused."""
    was_paused = bool(item.is_paused) and item.segment_started_at is not None
    close_segment(item, now)
    if item.started_at is None:
        item.started_at = now
    item.segment_started_at = now
    item.is_paused = not was_paused
    return item.is_paused