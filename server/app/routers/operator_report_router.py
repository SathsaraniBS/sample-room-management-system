from collections import defaultdict
from typing import Dict, List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.tracker_model import SampleRoomTracker

router = APIRouter(
    prefix="/api/v1/operators",
    tags=["Operators Report"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/summary")
def get_operators_summary(db: Session = Depends(get_db)):
    trackers = db.query(SampleRoomTracker).all()

    # Dictionary to hold operator metrics
    # structure: { "Devindi": { total, completed, ongoing, pending } }
    summary_map: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"total": 0, "completed": 0, "ongoing": 0, "pending": 0}
    )

    for item in trackers:
        raw_op = (item.operator or "").strip()
        if not raw_op:
            operators = ["Unassigned"]
        else:
            # Handle multi-operator strings separated by "/" or "," (e.g., "Roshani / Krishanthi")
            operators = [op.strip() for op in raw_op.replace(",", "/").split("/") if op.strip()]
            if not operators:
                operators = ["Unassigned"]

        status = item.status or "Pending"

        # Attribute style metrics to EACH assigned operator
        for op in operators:
            summary_map[op]["total"] += 1
            if status == "Completed":
                summary_map[op]["completed"] += 1
            elif status == "Ongoing":
                summary_map[op]["ongoing"] += 1
            else:
                summary_map[op]["pending"] += 1

    result = []
    for name, stats in sorted(summary_map.items()):
        total = stats["total"]
        completed = stats["completed"]
        comp_pct = round((completed / total) * 100) if total > 0 else 0
        result.append(
            {
                "name": name,
                "total": total,
                "completed": completed,
                "ongoing": stats["ongoing"],
                "pending": stats["pending"],
                "completed_percentage": comp_pct,
            }
        )

    return result