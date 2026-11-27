from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from datetime import time

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.edit_window import (
    SETTING_KEY,
    describe_window,
    get_settings,
    invalidate_cache,
    is_window_open,
    next_window_change,
    now_local,
    parse_settings,
)
from app.core.permissions import require_admin
from app.models.setting_model import AppSetting
from app.models.user_model import User

router = APIRouter(prefix="/api/v1/settings", tags=["Settings"])


class EditWindowIn(BaseModel):
    restricted: bool = True
    days: List[int] = Field(default_factory=list)
    start: str
    end: str

    @field_validator("days")
    @classmethod
    def check_days(cls, v: List[int]) -> List[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("Days must be 0 (Monday) to 6 (Sunday).")
        return sorted(set(v))

    @field_validator("start", "end")
    @classmethod
    def check_time(cls, v: str) -> str:
        try:
            return time.fromisoformat(v).strftime("%H:%M")
        except ValueError:
            raise ValueError("Time must look like 08:00.")


def build_payload() -> dict:
    cfg = get_settings()
    now = now_local()
    nxt = next_window_change(now, cfg)
    return {
        "restricted": cfg.restricted,
        "days": list(cfg.days),
        "start": cfg.start.strftime("%H:%M"),
        "end": cfg.end.strftime("%H:%M"),
        "description": describe_window(cfg),
        "is_open": is_window_open(now, cfg),
        "server_time": now.isoformat(),
        "next_change": nxt.isoformat() if nxt else None,
    }


@router.get("/edit-window", dependencies=[Depends(get_current_user)])
def read_edit_window():
    return build_payload()


@router.put("/edit-window")
def update_edit_window(
    data: EditWindowIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if data.start >= data.end:
        raise HTTPException(status_code=400, detail="End time must be after start time.")

    value = {
        "restricted": data.restricted,
        "days": data.days,
        "start": data.start,
        "end": data.end,
    }
    if parse_settings(value).days != tuple(data.days):
        raise HTTPException(status_code=400, detail="Invalid days.")

    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=value, updated_by=admin.email))
    else:
        row.value = value
        row.updated_by = admin.email
    db.commit()

    invalidate_cache()
    return build_payload()