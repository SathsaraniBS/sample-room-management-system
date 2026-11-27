import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.edit_window import is_window_open, next_window_change, now_local
from app.core.people_sync import canonicalize_names, clean, list_names
from app.core.permissions import can_modify_styles, require_admin, require_style_write_access
from app.core.timers import apply_status, fmt_hms, now_utc, toggle_pause, today_label
from app.models.event_model import StyleEvent
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User
from app.schemas.tracker_schema import (
    EventOut,
    OperatorUpdate,
    TrackerCreate,
    TrackerEdit,
    TrackerOut,
    TrackerUpdate,
)
from app.services.style_rules import normalize_category, plan_after_edit, plan_values

router = APIRouter(prefix="/api/v1/trackers", tags=["Trackers"])

# Columns the Edit dialog may change. Status, timers, operator and in-date status
# have their own routes.
EDITABLE_FIELDS = (
    "style_no", "forecast_month", "forecast_or_late_add", "merch", "direct_or_sub",
    "dev_house", "garment_tech", "product_type", "customer", "description",
    "sample_type", "size_details", "forecasted_qty", "seven_percent_planned",
    "sample_room_in_date", "planned_sample_finish_date", "smv_hours", "smv_minutes",
    "style_category", "criticality",
)

STATUS_NAMES = {"pending": "Pending", "ongoing": "Ongoing", "completed": "Completed"}


def get_item(db: Session, tracker_id: uuid.UUID) -> SampleRoomTracker:
    item = db.query(SampleRoomTracker).filter(SampleRoomTracker.id == tracker_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Style not found")
    return item


def log_event(
    db: Session,
    item: SampleRoomTracker,
    user: User,
    event_type: str,
    detail: str,
    operator: Optional[str] = None,
) -> None:
    db.add(
        StyleEvent(
            tracker_id=item.id,
            style_no=item.style_no,
            event_type=event_type,
            detail=detail,
            operator=operator if operator is not None else item.operator,
            actor_email=user.email,
            actor_name=user.name,
        )
    )


def completion_detail(item: SampleRoomTracker) -> str:
    parts = [f"Actual work time {fmt_hms(item.work_seconds)}"]
    if item.smv_hours:
        smv_seconds = int(item.smv_hours * 3600)
        diff = item.work_seconds - smv_seconds
        direction = "over" if diff > 0 else "under"
        parts.append(f"SMV {fmt_hms(smv_seconds)} ({direction} by {fmt_hms(abs(diff))})")
    if item.down_seconds:
        parts.append(f"downtime {fmt_hms(item.down_seconds)}")
    return ", ".join(parts)


@router.get("/", response_model=List[TrackerOut], dependencies=[Depends(get_current_user)])
def get_trackers(db: Session = Depends(get_db)):
    return db.query(SampleRoomTracker).all()


@router.get("/permissions")
def get_edit_permissions(user: User = Depends(get_current_user)):
    """Tells the client whether style edit/delete is allowed right now.

    The client must use server_time (not the browser clock) and must not
    treat this as security. The write routes enforce the rule themselves.
    """
    now = now_local()
    is_admin = user.role == "admin"
    nxt = None if is_admin else next_window_change(now)
    return {
        "can_modify": True if is_admin else is_window_open(now),
        "server_time": now.isoformat(),
        "next_change": nxt.isoformat() if nxt else None,
    }


@router.get("/events", response_model=List[EventOut], dependencies=[Depends(require_admin)])
def recent_events(limit: int = 200, db: Session = Depends(get_db)):
    limit = max(1, min(limit, 500))
    return db.query(StyleEvent).order_by(StyleEvent.created_at.desc()).limit(limit).all()


@router.post("/", response_model=TrackerOut)
def create_tracker(
    data: TrackerCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    values = canonicalize_names(db, data.model_dump())
    values["style_category"] = normalize_category(values.get("style_category"))
    # Planned hours and the SMV Countdown budget always come from the server's own calculation.
    plan = plan_values(values.get("forecasted_qty"), values.get("smv_minutes"), values["style_category"])
    if plan:
        values.update(plan)
    new_item = SampleRoomTracker(**values)
    db.add(new_item)
    db.flush()  # gives the new style its id for the audit entry
    log_event(db, new_item, user, "created", f"Style {new_item.style_no} added")
    db.commit()
    db.refresh(new_item)
    return new_item


@router.patch("/{tracker_id}/status", response_model=TrackerOut)
def update_status(
    tracker_id: uuid.UUID,
    status_data: TrackerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    item = get_item(db, tracker_id)

    new_status = STATUS_NAMES.get(status_data.status.strip().lower())
    if new_status is None:
        raise HTTPException(status_code=400, detail="Status must be Pending, Ongoing or Completed.")

    old_status = item.status or "Pending"
    if new_status == old_status:
        return item

    apply_status(item, new_status, now_utc())

    detail = f"Status: {old_status} -> {new_status}"
    if new_status == "Completed":
        detail += f". Finished {item.actual_sample_finished_date}. {completion_detail(item)}"
    elif new_status == "Pending":
        detail += ". Timers reset"
    log_event(db, item, user, "status", detail)

    db.commit()
    db.refresh(item)
    return item


@router.patch("/{tracker_id}/operator", response_model=TrackerOut)
def update_operator(
    tracker_id: uuid.UUID,
    data: OperatorUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    item = get_item(db, tracker_id)

    name = clean(data.operator or "")
    if name:
        official = {clean(n).lower(): n for n in list_names(db, "operator")}.get(name.lower())
        if official is None:
            raise HTTPException(
                status_code=400,
                detail="Unknown operator. Add the operator in Admin > Team > Operators first.",
            )
        name = official

    old = item.operator
    item.operator = name or None
    if old != item.operator:
        log_event(
            db, item, user, "operator", f"Operator: {old or '-'} -> {item.operator or '-'}"
        )

    db.commit()
    db.refresh(item)
    return item


@router.post("/{tracker_id}/toggle-in-date", response_model=TrackerOut)
def toggle_in_date(
    tracker_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    item = get_item(db, tracker_id)

    if (item.in_date_status or "").strip().lower() == "hand over":
        item.in_date_status = "Not Available"
        item.actual_in_date = None
        detail = "In Date Status: Hand Over -> Not Available. Actual In Date cleared"
    else:
        item.in_date_status = "Hand Over"
        item.actual_in_date = today_label()
        detail = f"In Date Status: Not Available -> Hand Over ({item.actual_in_date})"
        # Work starts when the in date is handed over, if it has not started yet.
        if (item.status or "Pending") == "Pending":
            apply_status(item, "Ongoing", now_utc())
            detail += ". Status: Pending -> Ongoing"

    log_event(db, item, user, "in_date", detail)
    db.commit()
    db.refresh(item)
    return item


@router.post("/{tracker_id}/toggle-pause", response_model=TrackerOut)
def toggle_pause_route(
    tracker_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    item = get_item(db, tracker_id)
    if item.status != "Ongoing":
        raise HTTPException(status_code=400, detail="Only an ongoing style can be paused.")

    paused = toggle_pause(item, now_utc())
    log_event(db, item, user, "pause", "Paused. Downtime started" if paused else "Resumed. Work continues")

    db.commit()
    db.refresh(item)
    return item


@router.put("/{tracker_id}", response_model=TrackerOut)
def edit_tracker(
    tracker_id: uuid.UUID,
    data: TrackerEdit,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    """Edit a style's details. Admin any time, merchandiser only in the Friday window."""
    item = get_item(db, tracker_id)

    provided = data.model_dump(exclude_unset=True)  # fields the client really sent
    full = data.model_dump()
    full["operator"] = item.operator  # operator is changed only via its own route
    canonical = canonicalize_names(db, full)

    # Recalculate the planned hours only when the category, Forecast Qty or SMV really changed.
    new_category = normalize_category(
        canonical.get("style_category") if "style_category" in provided else item.style_category
    )
    new_qty = canonical.get("forecasted_qty") if "forecasted_qty" in provided else item.forecasted_qty
    if isinstance(new_qty, str):
        new_qty = new_qty.strip() or None
    new_smv = canonical.get("smv_minutes") if "smv_minutes" in provided else item.smv_minutes
    plan = plan_after_edit(
        item.style_category, item.forecasted_qty, item.smv_minutes, new_category, new_qty, new_smv
    )
    if plan:
        canonical.update(plan)
        provided.update(plan)

    changed = []
    for field in EDITABLE_FIELDS:
        if field not in provided:
            continue  # not sent: leave the saved value alone
        new = canonical.get(field)
        if isinstance(new, str):
            new = new.strip() or None
        if new != getattr(item, field):
            setattr(item, field, new)
            changed.append(field)

    if not changed:
        return item

    log_event(db, item, user, "edited", "Edited: " + ", ".join(changed))
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{tracker_id}")
def delete_tracker(
    tracker_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_style_write_access),
):
    item = get_item(db, tracker_id)
    log_event(db, item, user, "deleted", f"Style {item.style_no} deleted")
    db.delete(item)
    db.commit()
    return {"message": "Deleted successfully"}