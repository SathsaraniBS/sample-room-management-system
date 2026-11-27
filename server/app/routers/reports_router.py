from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.edit_window import TZ, now_local
from app.core.permissions import require_admin
from app.models.setting_model import AppSetting
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["Reports"],
    dependencies=[Depends(get_current_user)],
)

SAH_FACTOR = 0.07          # SAH = SMV x 0.07 (SMV is stored in hours)
CYCLE_START_DAY = 25       # a cycle runs from the 25th to the 25th
ROLLOVER_HOUR = 20         # the new cycle starts at 8:00 PM on the 24th
MIN_MEASURED_SECONDS = 60  # styles worked for less than this are left out of efficiency
SUNDAY = 6                 # date.weekday(): Monday=0 ... Sunday=6
SNAPSHOT_PREFIX = "cycle_snapshot:"


# ---------- cycle helpers ----------

def cycle_start_for(moment: datetime) -> date:
    """The 25th that starts the cycle containing `moment`.
    The rollover is 8 PM on the 24th, so shift the clock by 4 hours and use the plain 25th rule."""
    shifted = moment.astimezone(TZ) + timedelta(hours=24 - ROLLOVER_HOUR)
    d = shifted.date()
    if d.day >= CYCLE_START_DAY:
        return d.replace(day=CYCLE_START_DAY)
    last_of_previous_month = d.replace(day=1) - timedelta(days=1)
    return last_of_previous_month.replace(day=CYCLE_START_DAY)


def add_months(start: date, n: int) -> date:
    index = start.year * 12 + (start.month - 1) + n
    return date(index // 12, index % 12 + 1, CYCLE_START_DAY)


def cycle_info(start: date, current_start: date) -> dict:
    nxt = add_months(start, 1)
    return {
        "id": start.isoformat(),
        "label": f"{start:%b} {start.day} – {nxt:%b} {nxt.day}",
        "start": start.isoformat(),
        "end": nxt.isoformat(),
        "is_current": start == current_start,
    }


def parse_cycle(value: str) -> date:
    try:
        start = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="cycle must look like 2026-10-25")
    if start.day != CYCLE_START_DAY:
        raise HTTPException(status_code=400, detail="A cycle always starts on the 25th.")
    return start


# ---------- calculations ----------

def to_record(item: SampleRoomTracker) -> dict:
    ended = item.ended_at
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=timezone.utc)
    ended = ended.astimezone(TZ)
    work_seconds = item.work_seconds or 0
    smv = item.smv_hours or 0.0
    return {
        "ended": ended,
        "day": ended.date(),
        "sah": smv * SAH_FACTOR,
        "hours": work_seconds / 3600,
        "measured": work_seconds >= MIN_MEASURED_SECONDS,
        "has_smv": bool(item.smv_hours),
    }


def summarize(records: List[dict]) -> dict:
    """KPI numbers for a group of completed styles. Sundays are not working days."""
    working = [r for r in records if r["day"].weekday() != SUNDAY]
    measured = [r for r in working if r["measured"]]
    hours = sum(r["hours"] for r in measured)
    sah_measured = sum(r["sah"] for r in measured)
    return {
        "styles": len(working),
        "styles_measured": len(measured),
        "styles_without_smv": sum(1 for r in working if not r["has_smv"]),
        "excluded_sunday_styles": len(records) - len(working),
        "sah": round(sum(r["sah"] for r in working), 2),
        "hours": round(hours, 2),
        "efficiency": round(sah_measured / hours * 100, 1) if hours > 0 else None,
    }


def bucket(key: str, label: str, short: str, group: List[dict]) -> dict:
    return {"key": key, "label": label, "short": short, **summarize(group)}


def build_details(records: List[dict]) -> dict:
    """Everything the report shows for one cycle. This is also what gets frozen."""
    daily: Dict[date, List[dict]] = defaultdict(list)
    weekly: Dict[date, List[dict]] = defaultdict(list)
    for r in records:
        if r["day"].weekday() == SUNDAY:
            continue
        daily[r["day"]].append(r)
        weekly[r["day"] - timedelta(days=r["day"].weekday())].append(r)

    daily_out = [
        bucket(d.isoformat(), f"{d:%a} {d.day} {d:%b}", f"{d.day} {d:%b}", group)
        for d, group in sorted(daily.items())
    ]
    weekly_out = []
    for monday, group in sorted(weekly.items()):
        saturday = monday + timedelta(days=5)
        weekly_out.append(
            bucket(
                monday.isoformat(),
                f"{monday.day} {monday:%b} – {saturday.day} {saturday:%b}",
                f"{monday.day} {monday:%b}",
                group,
            )
        )
    return {"kpi": summarize(records), "daily": daily_out, "weekly": weekly_out}


# ---------- frozen snapshots ----------

def load_snapshots(db: Session) -> Dict[str, dict]:
    rows = (
        db.query(AppSetting)
        .filter(AppSetting.key.startswith(SNAPSHOT_PREFIX, autoescape=True))
        .all()
    )
    return {row.key[len(SNAPSHOT_PREFIX):]: row.value for row in rows}


def freeze_finished_cycles(
    db: Session, by_cycle: Dict[date, List[dict]], current_start: date, snapshots: Dict[str, dict]
) -> Dict[str, dict]:
    """Saves a snapshot for every finished cycle that does not have one yet."""
    new: Dict[str, dict] = {}
    for start, records in by_cycle.items():
        sid = start.isoformat()
        if start < current_start and sid not in snapshots:
            new[sid] = build_details(records)
    if not new:
        return snapshots

    for sid, details in new.items():
        db.add(AppSetting(key=SNAPSHOT_PREFIX + sid, value=details, updated_by="system: cycle rollover"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # another request froze it first
        return load_snapshots(db)
    return {**snapshots, **new}


# ---------- routes ----------

@router.get("/efficiency")
def efficiency_report(cycle: Optional[str] = None, db: Session = Depends(get_db)):
    current_start = cycle_start_for(now_local())
    start = parse_cycle(cycle) if cycle else current_start

    items = (
        db.query(SampleRoomTracker)
        .filter(SampleRoomTracker.status == "Completed", SampleRoomTracker.ended_at.isnot(None))
        .all()
    )

    by_cycle: Dict[date, List[dict]] = defaultdict(list)
    for item in items:
        record = to_record(item)
        by_cycle[cycle_start_for(record["ended"])].append(record)

    snapshots = freeze_finished_cycles(db, by_cycle, current_start, load_snapshots(db))

    def details_for(s: date):
        sid = s.isoformat()
        if s < current_start and sid in snapshots:
            return snapshots[sid], True   # frozen: never changes again
        return build_details(by_cycle.get(s, [])), False

    starts = set(by_cycle) | {date.fromisoformat(k) for k in snapshots} | {current_start}
    cycles = []
    for s in sorted(starts, reverse=True):
        details, frozen = details_for(s)
        cycles.append({**cycle_info(s, current_start), "frozen": frozen, **details["kpi"]})

    details, frozen = details_for(start)
    return {
        "cycle": {**cycle_info(start, current_start), "frozen": frozen},
        "cycles": cycles,
        "kpi": details["kpi"],
        "daily": details["daily"],
        "weekly": details["weekly"],
        "rules": {
            "sah_factor": SAH_FACTOR,
            "min_measured_seconds": MIN_MEASURED_SECONDS,
            "rollover": "8:00 PM on the 24th",
        },
    }


@router.post("/efficiency/refreeze")
def refreeze_cycle(
    cycle: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Admin only. Deletes a frozen snapshot so the cycle is recalculated from the
    current data and frozen again the next time the report is opened."""
    start = parse_cycle(cycle)
    if start >= cycle_start_for(now_local()):
        raise HTTPException(status_code=400, detail="Only finished cycles are frozen.")

    row = db.get(AppSetting, SNAPSHOT_PREFIX + start.isoformat())
    if row is None:
        return {"message": "That cycle is not frozen yet. Nothing to do."}
    db.delete(row)
    db.commit()
    return {"message": f"Cycle {start.isoformat()} will be recalculated and frozen again."}