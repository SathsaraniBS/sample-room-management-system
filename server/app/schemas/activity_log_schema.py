from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel


class ActivityLogOut(BaseModel):
    id: UUID
    created_at: datetime
    actor_name: str
    actor_role: str
    category: str
    severity: str
    tracker_id: Optional[str] = None
    style_no: Optional[str] = None
    operator: Optional[str] = None
    smv_hours: Optional[float] = None
    smv_remaining_sec: Optional[int] = None
    downtime_sec: int
    action_title: str
    detail: str

    class Config:
        from_attributes = True


class ActivityLogKPIs(BaseModel):
    total_events: int
    smv_and_handover_events: int
    downtime_incidents: int
    status_completions: int


class ActivityLogPageOut(BaseModel):
    kpis: ActivityLogKPIs
    items: List[ActivityLogOut]


class SmvZeroAlertIn(BaseModel):
    tracker_id: str