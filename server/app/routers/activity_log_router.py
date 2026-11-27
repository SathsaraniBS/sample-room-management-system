from datetime import date, datetime, time
from typing import Optional
import pytz
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.activity_log_model import ActivityLog
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User
from app.schemas.activity_log_schema import (
    ActivityLogKPIs,
    ActivityLogPageOut,
    SmvZeroAlertIn,
)
from app.services.activity_logger import record_activity

router = APIRouter(
    prefix="/api/v1/activity-logs",
    tags=["Activity Logs"],
    dependencies=[Depends(get_current_user)],
)

COLOMBO = pytz.timezone("Asia/Colombo")


@router.get("/", response_model=ActivityLogPageOut)
def list_activity_logs(
    category: Optional[str] = Query(None),
    operator: Optional[str] = Query(None),
    style_no: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    limit: int = Query(250, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    # Global KPIs across audit trail
    total_events = db.query(func.count(ActivityLog.id)).scalar() or 0
    smv_handover = (
        db.query(func.count(ActivityLog.id))
        .filter(ActivityLog.category.in_(["In-Date Status", "SMV & Downtime"]))
        .scalar()
        or 0
    )
    downtime_incidents = (
        db.query(func.count(ActivityLog.id))
        .filter(ActivityLog.action_title.ilike("%Down Time Started%"))
        .scalar()
        or 0
    )
    status_completions = (
        db.query(func.count(ActivityLog.id))
        .filter(ActivityLog.action_title.ilike("%Completed%"))
        .scalar()
        or 0
    )

    q = db.query(ActivityLog)

    if category and category != "all":
        q = q.filter(ActivityLog.category == category)
    if operator and operator != "all":
        q = q.filter(ActivityLog.operator == operator)
    if style_no and style_no.strip():
        q = q.filter(ActivityLog.style_no.ilike(f"%{style_no.strip()}%"))
    if date_from:
        start_utc = COLOMBO.localize(datetime.combine(date_from, time.min)).astimezone(pytz.utc)
        q = q.filter(ActivityLog.created_at >= start_utc)
    if date_to:
        end_utc = COLOMBO.localize(datetime.combine(date_to, time.max)).astimezone(pytz.utc)
        q = q.filter(ActivityLog.created_at <= end_utc)

    items = q.order_by(ActivityLog.created_at.desc()).limit(limit).all()

    return ActivityLogPageOut(
        kpis=ActivityLogKPIs(
            total_events=total_events,
            smv_and_handover_events=smv_handover,
            downtime_incidents=downtime_incidents,
            status_completions=status_completions,
        ),
        items=items,
    )


@router.post("/smv-alert", status_code=201)
def log_smv_zero_reached(
    body: SmvZeroAlertIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Deduplicated endpoint called when a live SMV countdown crosses 00:00:00."""
    tracker = db.query(SampleRoomTracker).filter(SampleRoomTracker.id == body.tracker_id).first()
    if not tracker:
        raise HTTPException(status_code=404, detail="Tracker not found.")

    # Prevent duplicate alerts for the same style run
    existing = (
        db.query(ActivityLog)
        .filter(
            ActivityLog.tracker_id == str(tracker.id),
            ActivityLog.action_title == "SMV Target Time Elapsed",
            ActivityLog.created_at >= (tracker.started_at or tracker.created_at),
        )
        .first()
    )
    if existing:
        return {"logged": False, "reason": "Already recorded for current run"}

    record_activity(
        db,
        category="SMV & Downtime",
        severity="alert",
        action_title="SMV Target Time Elapsed",
        detail=f"Style {tracker.style_no} reached 00:00:00 SMV countdown while still Ongoing.",
        user=user,
        tracker=tracker,
    )
    db.commit()
    return {"logged": True}