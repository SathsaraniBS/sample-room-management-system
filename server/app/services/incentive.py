"""Efficiency and incentive calculation. Slab values come from the database
(incentive_slabs), never from this file."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, Optional, Sequence

SAMPLE = "SAMPLE"
BULK = "BULK"

D = Decimal


@dataclass(frozen=True)
class Slab:
    category: str
    min_eff: Decimal
    max_eff: Optional[Decimal]  # None = open ended (e.g. "10% and above")
    rate_crit_1: Decimal
    rate_crit_1_5: Decimal
    rate_crit_2: Decimal
    rating_label: str = ""


@dataclass(frozen=True)
class DayStyle:
    style_id: str
    smv_minutes: Decimal
    work_seconds: Decimal
    criticality: Decimal  # 1, 1.5 or 2
    category: str


@dataclass(frozen=True)
class DayResult:
    earned_minutes: Decimal
    actual_minutes: Decimal
    efficiency_pct: Decimal
    avg_crit: Decimal
    snapped_crit: Decimal
    category: str
    rating_label: str
    amount: Decimal
    # style_id -> share of the day's earned minutes (0..1)
    style_shares: Dict[str, Decimal] = field(default_factory=dict)


def snap_crit(avg: Decimal, low: Decimal = D("1.25"), high: Decimal = D("1.75")) -> Decimal:
    """Snap an SMV-weighted average criticality to 1, 1.5 or 2."""
    if avg >= high:
        return D("2")
    if avg >= low:
        return D("1.5")
    return D("1")


def find_slab(slabs: Sequence[Slab], category: str, eff: Decimal) -> Optional[Slab]:
    """First slab of this category whose [min_eff, max_eff) band contains eff."""
    for s in slabs:
        if s.category != category:
            continue
        if s.min_eff <= eff and (s.max_eff is None or eff < s.max_eff):
            return s
    return None  # below the lowest slab -> no incentive


def rate_for(slab: Slab, crit: Decimal) -> Decimal:
    """Rupees per day for this slab at the given (snapped) criticality."""
    if crit == D("2"):
        return slab.rate_crit_2
    if crit == D("1.5"):
        return slab.rate_crit_1_5
    return slab.rate_crit_1


def compute_day(
    styles: Sequence[DayStyle],
    slabs: Sequence[Slab],
    shift_minutes: Decimal,
    snap_low: Decimal = D("1.25"),
    snap_high: Decimal = D("1.75"),
) -> Optional[DayResult]:
    """One operator, one plant day, COMPLETED styles only. None when there is nothing to pay."""
    earned = sum((s.smv_minutes for s in styles), D(0))
    if not styles or earned <= 0:
        return None

    actual = sum((s.work_seconds for s in styles), D(0)) / D(60)
    if actual > 0:
        eff = earned / actual * 100
    elif shift_minutes > 0:
        eff = earned / shift_minutes * 100
    else:
        eff = D(0)

    avg_crit = sum((s.criticality * s.smv_minutes for s in styles), D(0)) / earned
    crit = snap_crit(avg_crit, snap_low, snap_high)
    bulk = sum(1 for s in styles if s.category == BULK)
    category = BULK if bulk * 2 > len(styles) else SAMPLE

    slab = find_slab(slabs, category, eff)
    amount = rate_for(slab, crit) if slab else D(0)

    return DayResult(
        earned_minutes=earned,
        actual_minutes=actual,
        efficiency_pct=eff,
        avg_crit=avg_crit,
        snapped_crit=crit,
        category=category,
        rating_label=slab.rating_label if slab else "",
        amount=amount,
        style_shares={s.style_id: s.smv_minutes / earned for s in styles},
    )