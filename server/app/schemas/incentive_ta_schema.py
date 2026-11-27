"""Pydantic response models for the Incentive page."""
from typing import List, Optional

from pydantic import BaseModel


class StyleIncentive(BaseModel):
    date: str                       # completion date, ISO
    style: str
    table: str                      # "regular" | "bulk"
    criticality: float
    efficiency: float               # 0.0608 = 6.08 %
    rating: Optional[str] = None    # R1..R21 from the scheme (None = below first paid band)
    band: Optional[str] = None
    daily_rate: float
    minutes: float                  # net working minutes of the style
    incentive: float                # daily_rate x minutes / shift_minutes
    team_size: int


class OperatorIncentive(BaseModel):
    operator: str
    epf: Optional[int] = None
    active_days: int
    style_count: int
    earned_smv_mins: float
    efficiency: float
    incentive: float
    styles: List[StyleIncentive]


class SchemeRow(BaseModel):
    rating: str
    criticality: float
    band: str
    eff_floor: float
    daily_rate: float


class SchemeInfo(BaseModel):
    source: str
    sheet: str
    shift_minutes: int
    regular: List[SchemeRow]
    bulk: List[SchemeRow]


class IncentiveSummary(BaseModel):
    source: str
    date: Optional[str] = None
    available_dates: List[str]
    operators: List[OperatorIncentive]
    total_payout: float
    styles_evaluated: int
    warnings: List[str]
    scheme: SchemeInfo


class SourceFile(BaseModel):
    name: str
    size_kb: float
    modified: str