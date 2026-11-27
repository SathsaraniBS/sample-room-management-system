from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.edit_window import TZ, describe_window, get_settings, now_local
from app.core.people_sync import clean
from app.core.permissions import require_admin
from app.models.event_model import StyleEvent
from app.models.setting_model import AppSetting
from app.models.tracker_model import SampleRoomTracker
from app.routers.reports_router import (
    MIN_MEASURED_SECONDS,
    ROLLOVER_HOUR,
    SUNDAY,
    add_months,
    cycle_info,
    cycle_start_for,
    parse_cycle,
    summarize,
    to_record,
)

router = APIRouter(
    prefix="/api/v1/admin/reports",
    tags=["Admin Reports"],
    dependencies=[Depends(require_admin)],
)

OVERDUE_LIST_LIMIT = 50
EXAMPLES = 5
PEOPLE_FIELDS = {
    "merchandisers": "merch",
    "garment_techs": "garment_tech",
    "operators": "operator",
}

# Plan dates are stored as text, so several common spellings are accepted.
DATE_FORMATS = ("%d %b %Y", "%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%b %d, %Y", "%d %B %Y")
# Spellings with no year, for example "30-Oct". The year closest to today is used.
YEARLESS_FORMATS = ("%d-%b", "%d %b", "%b %d", "%d/%m")


def parse_plan_date(value: Optional[str], today: date) -> Tuple[Optional[date], bool]:
    """Returns (date, year_was_assumed). (None, False) when the text cannot be read."""
    text = " ".join((value or "").split())
    if not text:
        return None, False

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date(), False
        except ValueError:
            continue

    for fmt in YEARLESS_FORMATS:
        try:
            # 2000 is a leap year, so "29-Feb" is read correctly.
            parsed = datetime.strptime(f"{text} 2000", f"{fmt} %Y")
        except ValueError:
            continue
        candidates = []
        for year in (today.year - 1, today.year, today.year + 1):
            try:
                candidates.append(date(year, parsed.month, parsed.day))
            except ValueError:
                continue  # for example 29 Feb in a non-leap year
        if candidates:
            return min(candidates, key=lambda c: abs((c - today).days)), True

    return None, False


def cycle_window(start: date):
    """The two moments (8 PM on the 24th) between which a cycle runs."""

    def boundary(d: date) -> datetime:
        return datetime.combine(d - timedelta(days=1), time(ROLLOVER_HOUR), tzinfo=TZ)

    return boundary(start), boundary(add_months(start, 1))


def prepare(item: SampleRoomTracker, today: date) -> dict:
    status = (item.status or "Pending").strip().title()
    plan, plan_assumed = parse_plan_date(item.planned_sample_finish_date, today)
    overdue = status != "Completed" and plan is not None and plan < today
    rec = to_record(item) if status == "Completed" and item.ended_at is not None else None
    return {
        "style_no": item.style_no,
        "customer": clean(item.customer or ""),
        "merch": clean(item.merch or ""),
        "garment_tech": clean(item.garment_tech or ""),
        "operator": clean(item.operator or ""),
        "status": status,
        "plan_raw": (item.planned_sample_finish_date or "").strip(),
        "plan": plan,
        "plan_assumed": plan_assumed,
        "overdue": overdue,
        "days_late": (today - plan).days if overdue else 0,
        "smv": item.smv_hours,
        "down_seconds": item.down_seconds or 0,
        "late_add": "late" in (item.forecast_or_late_add or "").lower(),
        "rec": rec,
    }


def delivery(cycle_rows: List[dict]) -> dict:
    on_time = late = no_plan = 0
    for r in cycle_rows:
        if r["plan"] is None:
            no_plan += 1
        elif r["rec"]["day"] <= r["plan"]:
            on_time += 1
        else:
            late += 1
    judged = on_time + late
    return {
        "completed": len(cycle_rows),
        "on_time": on_time,
        "late": late,
        "no_plan_date": no_plan,
        "on_time_pct": round(on_time / judged * 100, 1) if judged else None,
    }


def people_table(rows: List[dict], cycle_ids: set, field: str) -> List[dict]:
    groups: Dict[str, dict] = {}
    for r in rows:
        name = r[field] or "Unassigned"
        groups.setdefault(name.lower(), {"name": name, "rows": []})["rows"].append(r)

    out = []
    for g in groups.values():
        all_rows = g["rows"]
        cycle_rows = [r for r in all_rows if id(r) in cycle_ids]
        stats = delivery(cycle_rows)
        summary = summarize([r["rec"] for r in cycle_rows])
        out.append(
            {
                "name": g["name"],
                "total": len(all_rows),
                "pending": sum(1 for r in all_rows if r["status"] == "Pending"),
                "ongoing": sum(1 for r in all_rows if r["status"] == "Ongoing"),
                "overdue": sum(1 for r in all_rows if r["overdue"]),
                "completed_cycle": stats["completed"],
                "on_time_pct": stats["on_time_pct"],
                "sah": summary["sah"],
                "hours": summary["hours"],
                "efficiency": summary["efficiency"],
                "down_hours": round(sum(r["down_seconds"] for r in cycle_rows) / 3600, 2),
            }
        )
    out.sort(key=lambda p: (-p["total"], p["name"].lower()))
    return out


def check(key: str, label: str, matched: List[dict]) -> dict:
    return {
        "key": key,
        "label": label,
        "count": len(matched),
        "examples": [r["style_no"] for r in matched[:EXAMPLES]],
    }


@router.get("/operations")
def operations_report(cycle: Optional[str] = None, db: Session = Depends(get_db)):
    now = now_local()
    today = now.date()
    current_start = cycle_start_for(now)
    start = parse_cycle(cycle) if cycle else current_start
    window_start, window_end = cycle_window(start)

    rows = [prepare(item, today) for item in db.query(SampleRoomTracker).all()]
    in_cycle = [r for r in rows if r["rec"] and cycle_start_for(r["rec"]["ended"]) == start]
    cycle_ids = {id(r) for r in in_cycle}

    # --- cycle list for the selector ---
    starts = {cycle_start_for(r["rec"]["ended"]) for r in rows if r["rec"]} | {current_start, start}
    cycles = [cycle_info(s, current_start) for s in sorted(starts, reverse=True)]

    # --- overview (right now) ---
    overview = {
        "total": len(rows),
        "pending": sum(1 for r in rows if r["status"] == "Pending"),
        "ongoing": sum(1 for r in rows if r["status"] == "Ongoing"),
        "completed_all": sum(1 for r in rows if r["status"] == "Completed"),
        "overdue": sum(1 for r in rows if r["overdue"]),
        "late_adds": sum(1 for r in rows if r["late_add"]),
    }

    # --- overdue list ---
    overdue_rows = sorted((r for r in rows if r["overdue"]), key=lambda r: -r["days_late"])
    overdue = [
        {
            "style_no": r["style_no"],
            "customer": r["customer"],
            "merch": r["merch"],
            "operator": r["operator"],
            "status": r["status"],
            "plan": r["plan"].isoformat(),
            "days_late": r["days_late"],
        }
        for r in overdue_rows[:OVERDUE_LIST_LIMIT]
    ]

    # --- data quality ---
    data_quality = [
        check("missing_smv", "Styles without SMV", [r for r in rows if not r["smv"]]),
        check(
            "missing_operator",
            "Open styles without an operator",
            [r for r in rows if r["status"] != "Completed" and not r["operator"]],
        ),
        check("missing_plan_date", "Styles without a planned out date", [r for r in rows if not r["plan_raw"]]),
        check(
            "bad_plan_date",
            "Planned out dates that could not be read",
            [r for r in rows if r["plan_raw"] and r["plan"] is None],
        ),
        check(
            "plan_year_assumed",
            "Planned out dates without a year (nearest year assumed)",
            [r for r in rows if r["plan_assumed"]],
        ),
        check(
            "short_work",
            f"Completed this cycle with under {MIN_MEASURED_SECONDS} seconds of work",
            [r for r in in_cycle if not r["rec"]["measured"]],
        ),
        check(
            "sunday",
            "Completed on a Sunday this cycle (left out of efficiency)",
            [r for r in in_cycle if r["rec"]["day"].weekday() == SUNDAY],
        ),
    ]

    # --- activity (audit trail for this cycle) ---
    events = (
        db.query(StyleEvent)
        .filter(StyleEvent.created_at >= window_start, StyleEvent.created_at < window_end)
        .order_by(StyleEvent.created_at.desc())
        .all()
    )
    users: Dict[str, dict] = {}
    for e in events:
        key = (e.actor_email or "unknown").lower()
        u = users.setdefault(
            key,
            {"name": e.actor_name or key, "email": e.actor_email, "events": 0, "status_changes": 0, "deletes": 0},
        )
        u["events"] += 1
        if e.event_type == "status":
            u["status_changes"] += 1
        if e.event_type == "deleted":
            u["deletes"] += 1

    recent_deletes = [
        {
            "style_no": e.style_no,
            "actor": e.actor_name or e.actor_email,
            "when": e.created_at.isoformat() if e.created_at else None,
            "detail": e.detail,
        }
        for e in events
        if e.event_type == "deleted"
    ][:10]

    # --- edit window ---
    cfg = get_settings()
    setting = db.get(AppSetting, "edit_window")

    return {
        "cycle": cycle_info(start, current_start),
        "cycles": cycles,
        "overview": overview,
        "delivery": delivery(in_cycle),
        "people": {name: people_table(rows, cycle_ids, field) for name, field in PEOPLE_FIELDS.items()},
        "overdue": overdue,
        "overdue_total": len(overdue_rows),
        "data_quality": data_quality,
        "activity": {
            "total_events": len(events),
            "by_type": dict(Counter(e.event_type for e in events)),
            "users": sorted(users.values(), key=lambda u: -u["events"]),
            "recent_deletes": recent_deletes,
        },
        "edit_window": {
            "rule": describe_window(cfg),
            "restricted": cfg.restricted,
            "updated_by": setting.updated_by if setting else None,
            "updated_at": setting.updated_at.isoformat() if setting and setting.updated_at else None,
        },
    }