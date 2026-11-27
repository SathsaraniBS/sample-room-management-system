from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.people_sync import clean, fix_style_spelling, list_names
from app.core.permissions import require_admin
from app.models.tracker_model import SampleRoomTracker

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])

# Keys of the /workload response -> (people kind, tracker column)
WORKLOAD_LISTS = {
    "merchandisers": ("merchandiser", SampleRoomTracker.merch),
    "garment_techs": ("garment_tech", SampleRoomTracker.garment_tech),
}


class WorkloadItem(BaseModel):
    name: str
    count: int
    in_list: bool


class WorkloadOut(BaseModel):
    merchandisers: List[WorkloadItem]
    garment_techs: List[WorkloadItem]


def build_workload(db: Session, kind: str, column) -> List[WorkloadItem]:
    """Everyone who is allowed for this kind (merchandisers = active accounts) plus every
    name used in styles. Names are matched ignoring capital / small letters and extra
    spaces. The official spelling is used whenever there is one."""
    counts: dict = {}
    display: dict = {}

    rows = (
        db.query(func.trim(column), func.count(SampleRoomTracker.id))
        .filter(column.isnot(None))
        .group_by(func.trim(column))
        .all()
    )
    for raw_name, n in rows:
        name = clean(raw_name or "")
        if not name:
            continue
        key = name.lower()
        counts[key] = counts.get(key, 0) + n
        display.setdefault(key, name)

    items: dict = {}
    for name in list_names(db, kind):
        key = clean(name).lower()
        items[key] = WorkloadItem(name=name, count=counts.get(key, 0), in_list=True)

    # Names used in styles that are not in the list (for example a deactivated merchandiser)
    for key, n in counts.items():
        if key not in items:
            items[key] = WorkloadItem(name=display[key], count=n, in_list=False)

    return sorted(items.values(), key=lambda i: (-i.count, i.name.lower()))


@router.get("/workload", response_model=WorkloadOut, dependencies=[Depends(get_current_user)])
def workload(db: Session = Depends(get_db)):
    return WorkloadOut(
        **{key: build_workload(db, kind, col) for key, (kind, col) in WORKLOAD_LISTS.items()}
    )


@router.post("/fix-spelling", dependencies=[Depends(require_admin)])
def fix_spelling(db: Session = Depends(get_db)):
    """Rewrites the merch / GT / operator text in existing styles to the official spelling
    (for example 'sithumini' -> 'Sithumini')."""
    return {"updated": fix_style_spelling(db)}