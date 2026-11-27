import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.style_rules import normalize_category, normalize_criticality


class TrackerBase(BaseModel):
    forecast_month: Optional[str] = None
    forecast_or_late_add: Optional[str] = None
    merch: Optional[str] = None
    direct_or_sub: Optional[str] = None
    dev_house: Optional[str] = None
    garment_tech: Optional[str] = None
    operator: Optional[str] = None
    product_type: Optional[str] = None
    customer: Optional[str] = None
    style_no: str
    style_category: Optional[str] = "development"
    criticality: Optional[float] = 1.0
    description: Optional[str] = None
    sample_type: Optional[str] = None
    size_details: Optional[str] = None
    forecasted_qty: Optional[str] = None
    seven_percent_planned: Optional[str] = None
    sample_room_in_date: Optional[str] = None
    in_date_status: Optional[str] = None
    actual_in_date: Optional[str] = None
    planned_sample_finish_date: Optional[str] = None
    actual_sample_finished_date: Optional[str] = None
    smv_hours: Optional[float] = None
    smv_minutes: Optional[float] = Field(default=None, gt=0)
    status: Optional[str] = "Pending"

    @field_validator("style_category", mode="before")
    @classmethod
    def check_style_category(cls, v):
        return normalize_category(v)

    @field_validator("criticality", mode="before")
    @classmethod
    def check_criticality(cls, v):
        return normalize_criticality(v)


class TrackerCreate(TrackerBase):
    pass


class TrackerUpdate(BaseModel):
    status: str
    # Kept so older clients keep working. The server sets the finished date itself.
    actual_sample_finished_date: Optional[str] = None


class TrackerEdit(BaseModel):
    """Fields that can be changed from the Edit dialog.

    Status, timers, operator, in-date status and the actual dates are NOT here:
    they are managed by their own routes so the audit trail and timers stay correct.
    """

    style_no: str = Field(min_length=1)
    style_category: Optional[str] = None
    criticality: Optional[float] = None
    forecast_month: Optional[str] = None
    forecast_or_late_add: Optional[str] = None
    merch: Optional[str] = None
    direct_or_sub: Optional[str] = None
    dev_house: Optional[str] = None
    garment_tech: Optional[str] = None
    product_type: Optional[str] = None
    customer: Optional[str] = None
    description: Optional[str] = None
    sample_type: Optional[str] = None
    size_details: Optional[str] = None
    forecasted_qty: Optional[str] = None
    seven_percent_planned: Optional[str] = None
    sample_room_in_date: Optional[str] = None
    planned_sample_finish_date: Optional[str] = None
    # smv_hours (planned hours) is calculated by the server from these, it is not sent by the client.
    smv_minutes: Optional[float] = Field(default=None, gt=0)

    @field_validator("style_no")
    @classmethod
    def style_no_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Style no is required.")
        return v

    @field_validator("style_category", mode="before")
    @classmethod
    def check_style_category(cls, v):
        return normalize_category(v)

    @field_validator("criticality", mode="before")
    @classmethod
    def check_criticality(cls, v):
        return normalize_criticality(v)


class OperatorUpdate(BaseModel):
    operator: Optional[str] = None


class TrackerOut(TrackerBase):
    id: uuid.UUID
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    segment_started_at: Optional[datetime] = None
    work_seconds: int = 0
    down_seconds: int = 0
    is_paused: bool = False

    model_config = ConfigDict(from_attributes=True)


class EventOut(BaseModel):
    id: uuid.UUID
    style_no: Optional[str] = None
    event_type: str
    detail: Optional[str] = None
    operator: Optional[str] = None
    actor_name: Optional[str] = None
    actor_email: Optional[str] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)