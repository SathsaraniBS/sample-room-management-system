"""Builds the Incentive page data from completed styles. Pure functions, no database.

The rule (calculation itself lives in incentive.compute_day):

  * One operator, one plant day: the COMPLETED styles that finished that day are combined.
  * Efficiency = earned minutes / actual work minutes x 100, where
    earned minutes = Forecast Qty x SMV (minutes per piece)   (that is SAH x 60)
  * The efficiency band (Sample or Bulk table) and the criticality give ONE day rate.
  * That day rate is split across the day's styles by their share of the earned minutes.
  * Below the lowest band there is no incentive.

A style that cannot be calculated (no SMV, no work time ...) is never guessed. It is listed
in "skipped" with the reason, so the data can be fixed.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional, Sequence

from app.services.cycle import cycle_bounds, cycle_label, plant_day, to_plant
from app.services.incentive import BULK, SAMPLE, DayStyle, Slab, compute_day
from app.services.style_rules import normalize_category, parse_qty, parse_smv

D = Decimal
SHIFT_MINUTES = D(9 * 60)  # the scheme works on a 9 hour day (Earned Mins = Eff% x 9 x 60)


@dataclass(frozen=True)
class StyleRow:
    style_id: str
    style_no: str
    operator: Optional[str]
    ended_at: datetime  # timezone aware
    forecast_qty: Optional[str]
    smv_minutes: Optional[float]  # minutes per piece
    work_seconds: Optional[float]
    criticality: Optional[float]
    category: Optional[str]  # 'development' or 'bulk'


# ---------------------------------------------------------------- slabs ---


def parse_slab_rows(rows: Iterable[dict]) -> list[Slab]:
    """Rows of incentive_slabs.csv -> Slab objects. Raises ValueError with the line number."""
    slabs = []
    for number, row in enumerate(rows, start=2):  # line 1 is the header
        try:
            max_text = (row.get("max_eff") or "").strip()
            slabs.append(
                Slab(
                    category=row["category"].strip().upper(),
                    min_eff=D(row["min_eff"].strip()),
                    max_eff=D(max_text) if max_text else None,
                    rate_crit_1=D(row["rate_crit_1"].strip()),
                    rate_crit_1_5=D(row["rate_crit_1_5"].strip()),
                    rate_crit_2=D(row["rate_crit_2"].strip()),
                    rating_label=(row.get("rating_label") or "").strip(),
                )
            )
        except Exception as exc:  # bad number, missing column ...
            raise ValueError(f"Slab file, line {number}: {exc}") from exc
    return slabs


def validate_slabs(slabs: Sequence[Slab]) -> None:
    """Each category must be a clean ladder: no gaps, no overlaps, last band open ended."""
    if not slabs:
        raise ValueError("No slabs found.")
    by_category: dict[str, list[Slab]] = defaultdict(list)
    for s in slabs:
        if s.category not in (SAMPLE, BULK):
            raise ValueError(f"Unknown category {s.category!r}. Use SAMPLE or BULK.")
        by_category[s.category].append(s)
    for category, items in by_category.items():
        items = sorted(items, key=lambda s: s.min_eff)
        for i, s in enumerate(items):
            last = i == len(items) - 1
            if s.max_eff is None and not last:
                raise ValueError(f"{category}: only the highest band may be open ended ({s.min_eff}%).")
            if s.max_eff is not None and s.max_eff <= s.min_eff:
                raise ValueError(f"{category}: band {s.min_eff}-{s.max_eff} is empty.")
            if last and s.max_eff is not None:
                raise ValueError(f"{category}: the highest band ({s.min_eff}%) must be open ended.")
            if not last and s.max_eff != items[i + 1].min_eff:
                raise ValueError(
                    f"{category}: gap or overlap between {s.min_eff}-{s.max_eff} and {items[i + 1].min_eff}."
                )
            for rate in (s.rate_crit_1, s.rate_crit_1_5, s.rate_crit_2):
                if rate < 0:
                    raise ValueError(f"{category}: band {s.min_eff}% has a negative rate.")


# ---------------------------------------------------------------- cycles ---


def cycle_options(now: datetime, count: int = 12) -> list[dict]:
    """The current incentive cycle and the ones before it, newest first."""
    start, end = cycle_bounds(now)
    options = []
    for i in range(count):
        options.append(
            {
                "id": to_plant(start).date().isoformat(),
                "label": cycle_label(start),
                "is_current": i == 0,
                "start": start,
                "end": end,
            }
        )
        start, end = cycle_bounds(start - timedelta(seconds=1))
    return options


# ---------------------------------------------------------------- report ---


def _q(value: Decimal, places: str = "0.01") -> Decimal:
    return value.quantize(D(places), rounding=ROUND_HALF_UP)


def _f(value: Decimal, places: str = "0.01") -> float:
    return float(_q(value, places))


def split_amount(amount: Decimal, shares: dict) -> dict:
    """Splits a day's amount by share, in whole paisa, so the parts add up to the amount."""
    parts = {key: _q(amount * share) for key, share in shares.items()}
    difference = amount - sum(parts.values(), D(0))
    if difference and parts:
        parts[max(shares, key=lambda key: shares[key])] += difference
    return parts


def _skip_reason(row: StyleRow) -> Optional[str]:
    if not (row.operator or "").strip():
        return "No operator assigned"
    if parse_smv(row.smv_minutes) is None:
        return "No SMV (minutes) entered"
    if parse_qty(row.forecast_qty) is None:
        return "Forecast Qty is not a whole number"
    if not row.work_seconds or row.work_seconds <= 0:
        return "No work time recorded"
    return None


def build_report(
    rows: Sequence[StyleRow], slabs: Sequence[Slab], shift_minutes: Decimal = SHIFT_MINUTES
) -> dict:
    skipped = []
    groups: dict[tuple, list] = defaultdict(list)
    names: dict[str, str] = {}

    for row in rows:
        reason = _skip_reason(row)
        if reason:
            skipped.append(
                {
                    "style_no": row.style_no,
                    "operator": (row.operator or "").strip() or None,
                    "date": plant_day(row.ended_at).isoformat(),
                    "reason": reason,
                }
            )
            continue
        operator = row.operator.strip()
        names.setdefault(operator.lower(), operator)
        earned = D(parse_qty(row.forecast_qty)) * parse_smv(row.smv_minutes)
        groups[(operator.lower(), plant_day(row.ended_at))].append(
            (
                row,
                DayStyle(
                    style_id=row.style_id,
                    smv_minutes=earned,
                    work_seconds=D(str(row.work_seconds)),
                    criticality=D(str(row.criticality or 1)),
                    category=BULK if normalize_category(row.category) == "bulk" else SAMPLE,
                ),
            )
        )

    per_operator: dict[str, dict] = {}
    all_days: set[date] = set()
    for (operator_key, day), items in groups.items():
        result = compute_day([item[1] for item in items], slabs, shift_minutes)
        if result is None:
            continue
        all_days.add(day)
        amounts = split_amount(result.amount, result.style_shares)
        entry = per_operator.setdefault(
            operator_key,
            {"operator": names[operator_key], "days": [], "earned": D(0), "actual": D(0), "incentive": D(0), "styles": 0},
        )
        entry["earned"] += result.earned_minutes
        entry["actual"] += result.actual_minutes
        entry["incentive"] += result.amount
        entry["styles"] += len(items)
        entry["days"].append(
            {
                "date": day.isoformat(),
                "earned_minutes": _f(result.earned_minutes),
                "actual_minutes": _f(result.actual_minutes),
                "efficiency_pct": _f(result.efficiency_pct),
                "category": result.category,
                "criticality": float(result.snapped_crit),
                "rating": result.rating_label,
                "amount": _f(result.amount),
                "styles": [
                    {
                        "style_id": row.style_id,
                        "style_no": row.style_no,
                        "earned_minutes": _f(style.smv_minutes),
                        "share_pct": _f(result.style_shares[row.style_id] * 100),
                        "criticality": float(style.criticality),
                        "amount": _f(amounts[row.style_id]),
                    }
                    for row, style in sorted(items, key=lambda item: item[0].style_no.lower())
                ],
            }
        )

    operators = []
    for entry in per_operator.values():
        entry["days"].sort(key=lambda d: d["date"])
        operators.append(
            {
                "operator": entry["operator"],
                "active_days": len(entry["days"]),
                "style_count": entry["styles"],
                "earned_minutes": _f(entry["earned"]),
                "actual_minutes": _f(entry["actual"]),
                "efficiency_pct": _f(entry["earned"] / entry["actual"] * 100) if entry["actual"] > 0 else None,
                "incentive": _f(entry["incentive"]),
                "days": entry["days"],
            }
        )
    operators.sort(key=lambda o: (-o["incentive"], o["operator"].lower()))
    skipped.sort(key=lambda s: (s["date"], s["style_no"].lower()))

    return {
        "days": sorted(d.isoformat() for d in all_days),
        "operators": operators,
        "total_incentive": _f(sum((entry["incentive"] for entry in per_operator.values()), D(0))),
        "style_count": sum(o["style_count"] for o in operators),
        "skipped": skipped,
    }