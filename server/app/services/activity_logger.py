from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session

from app.models.activity_log_model import ActivityLog
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User


def snapshot_tracker_timers(tracker: SampleRoomTracker, now: Optional[datetime] = None) -> tuple[Optional[int], int]:
    """Calculates exact (smv_remaining_sec, downtime_sec) at `now`."""
    now = now or datetime.now(timezone.utc)
    work_sec = int(tracker.work_seconds or 0)
    down_sec = int(tracker.down_seconds or 0)

    if tracker.status == "Ongoing" and tracker.segment_started_at:
        seg_start = tracker.segment_started_at
        if seg_start.tzinfo is None:
            seg_start = seg_start.replace(tzinfo=timezone.utc)
        delta = max(0, int((now - seg_start).total_seconds()))
        if tracker.is_paused:
            down_sec += delta
        else:
            work_sec += delta

    if tracker.smv_hours is None:
        return None, down_sec

    target_sec = int(round(float(tracker.smv_hours) * 3600))
    return target_sec - work_sec, down_sec


def format_hms(seconds: Optional[int]) -> str:
    if seconds is None:
        return "N/A"
    sign = "-" if seconds < 0 else ""
    s = abs(int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{sign}{h:02d}:{m:02d}:{sec:02d}"


def record_activity(
    db: Session,
    *,
    category: str,
    action_title: str,
    detail: str,
    severity: str = "info",
    user: Optional[User] = None,
    tracker: Optional[SampleRoomTracker] = None,
    style_no: Optional[str] = None,
    operator: Optional[str] = None,
) -> ActivityLog:
    smv_hours = float(tracker.smv_hours) if (tracker and tracker.smv_hours is not None) else None
    smv_rem, down_sec = snapshot_tracker_timers(tracker) if tracker else (None, 0)

    entry = ActivityLog(
        actor_name=user.name if user else "System Engine",
        actor_role=user.role if user else "system",
        category=category,
        severity=severity,
        tracker_id=str(tracker.id) if tracker else None,
        style_no=style_no or (tracker.style_no if tracker else None),
        operator=operator if operator is not None else (tracker.operator if tracker else None),
        smv_hours=smv_hours,
        smv_remaining_sec=smv_rem,
        downtime_sec=down_sec,
        action_title=action_title,
        detail=detail,
    )
    db.add(entry)
    return entry