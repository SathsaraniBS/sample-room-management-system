from typing import List, Optional
from pydantic import BaseModel, ConfigDict


class IncentiveSlabBase(BaseModel):
    min_efficiency: float
    max_efficiency: float
    rate_per_piece: float


class IncentiveSlabCreate(IncentiveSlabBase):
    pass


class IncentiveSlabOut(IncentiveSlabBase):
    id: str

    model_config = ConfigDict(from_attributes=True)


class IncentiveCalculationRequest(BaseModel):
    operator_name: str
    total_pieces_produced: int
    total_hours_worked: float
    target_efficiency: float = 100.0


class IncentiveReportOut(BaseModel):
    operator_name: str
    total_pieces: int
    hours_worked: float
    achieved_efficiency: float
    incentive_earned: float

    model_config = ConfigDict(from_attributes=True)