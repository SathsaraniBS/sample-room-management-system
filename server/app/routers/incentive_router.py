from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import require_admin
from app.models.incentive_slab_model import IncentiveSlab
from app.models.tracker_model import SampleRoomTracker
from app.models.incentive_slab_model import IncentiveSlab as Slab
from app.services.incentive_report import StyleRow, build_report, cycle_options

# Payout figures: admin only.
router = APIRouter(
    prefix="/api/v1/incentive", tags=["Incentive"], dependencies=[Depends(require_admin)]
)


def load_slabs(db: Session) -> list[Slab]:
    rows = db.query(IncentiveSlab).all()
    return [
        Slab(
            category=r.category,
            min_eff=Decimal(r.min_eff),
            max_eff=None if r.max_eff is None else Decimal(r.max_eff),
            rate_crit_1=Decimal(r.rate_crit_1),
            rate_crit_1_5=Decimal(r.rate_crit_1_5),
            rate_crit_2=Decimal(r.rate_crit_2),
            rating_label=r.rating_label or "",
        )
        for r in rows
    ]


@router.get("/summary")
def incentive_summary(cycle: Optional[str] = None, db: Session = Depends(get_db)):
    """Operator incentive for one cycle (25th - 24th). `cycle` is the id from the cycles list."""
    options = cycle_options(datetime.now(timezone.utc))
    if cycle:
        chosen = next((o for o in options if o["id"] == cycle), None)
        if chosen is None:
            raise HTTPException(status_code=400, detail="Unknown cycle.")
    else:
        chosen = options[0]

    slabs = load_slabs(db)
    if not slabs:
        raise HTTPException(
            status_code=503,
            detail="The incentive scheme is not loaded yet. Run seed_incentive_slabs.py once.",
        )

    completed = SampleRoomTracker.status == "Completed"
    trackers = (
        db.query(SampleRoomTracker)
        .filter(completed, SampleRoomTracker.ended_at >= chosen["start"], SampleRoomTracker.ended_at < chosen["end"])
        .all()
    )
    not_dated = db.query(SampleRoomTracker).filter(completed, SampleRoomTracker.ended_at.is_(None)).count()

    rows = [
        StyleRow(
            style_id=str(t.id),
            style_no=t.style_no,
            operator=t.operator,
            ended_at=t.ended_at,
            forecast_qty=t.forecasted_qty,
            smv_minutes=t.smv_minutes,
            work_seconds=t.work_seconds,
            criticality=t.criticality,
            category=t.style_category,
        )
        for t in trackers
    ]

    report = build_report(rows, slabs)
    report["cycle"] = {"id": chosen["id"], "label": chosen["label"], "is_current": chosen["is_current"]}
    report["cycles"] = [{"id": o["id"], "label": o["label"], "is_current": o["is_current"]} for o in options]
    report["not_dated"] = not_dated
    return report