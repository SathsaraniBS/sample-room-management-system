"""Style categories and the planned-hours rule (same as the Sample Room Excel sheet).

    SAH               = Forecast Qty x SMV (minutes) / 60
    Planning with 7%  = SAH / 7%

Bulk styles use 15% instead of 7%.
The "SMV Countdown" in the style table counts down from the planned hours.
They are stored in smv_hours, so the timers need no change.

This file is the single source of truth on the server. The browser has a matching
copy in client/src/lib/styleRules.ts. If a percentage changes, change both files.
"""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

DEFAULT_CATEGORY = "development"

STYLE_CATEGORY_RULES = {
    "development": {"label": "Development Sample", "planned_pct": 7},
    "bulk": {"label": "Bulk Style", "planned_pct": 15},
}

_DIGITS_RE = re.compile(r"[0-9]+")

CRITICALITY_CHOICES = (1.0, 1.5, 2.0)  # the three levels of the incentive scheme


def normalize_category(value) -> str:
    """Returns 'development' or 'bulk'. Empty means the default. Anything else is an error."""
    if value is None:
        return DEFAULT_CATEGORY
    key = str(value).strip().lower()
    if not key:
        return DEFAULT_CATEGORY
    if key not in STYLE_CATEGORY_RULES:
        raise ValueError("Style category must be 'development' or 'bulk'.")
    return key


def normalize_criticality(value) -> float:
    """1, 1.5 or 2. Empty means 1. Anything else is an error."""
    if value is None or str(value).strip() == "":
        return 1.0
    try:
        number = float(str(value).strip())
    except ValueError:
        raise ValueError("Criticality must be 1, 1.5 or 2.")
    if number not in CRITICALITY_CHOICES:
        raise ValueError("Criticality must be 1, 1.5 or 2.")
    return number


def parse_qty(value) -> Optional[int]:
    """'1,500' -> 1500. Not a whole number above zero -> None."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "")
    if not _DIGITS_RE.fullmatch(text):
        return None
    qty = int(text)
    return qty if qty > 0 else None


def parse_smv(value) -> Optional[Decimal]:
    """SMV in minutes per piece. Not a number above zero -> None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        smv = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return smv if smv.is_finite() and smv > 0 else None


def sah_hours(forecast_qty, smv_minutes) -> Optional[Decimal]:
    """SAH = Forecast Qty x SMV (minutes) / 60, rounded half up to 3 decimals."""
    qty, smv = parse_qty(forecast_qty), parse_smv(smv_minutes)
    if qty is None or smv is None:
        return None
    return (Decimal(qty) * smv / 60).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def planned_hours(forecast_qty, smv_minutes, category) -> Optional[Decimal]:
    """Planned hours = SAH / (percentage / 100), rounded half up to 2 decimals.

    Worked from the exact SAH (not the rounded one), like the Excel sheet.
    """
    qty, smv = parse_qty(forecast_qty), parse_smv(smv_minutes)
    if qty is None or smv is None:
        return None
    pct = Decimal(STYLE_CATEGORY_RULES[normalize_category(category)]["planned_pct"])
    return (Decimal(qty) * smv * 100 / (60 * pct)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def plan_values(forecast_qty, smv_minutes, category) -> Optional[dict]:
    """The columns to store, or None when the plan cannot be calculated.

    seven_percent_planned : planned hours as text, for display ("6.07")
    smv_hours             : the same planned hours, the budget the SMV Countdown counts down from
    """
    planned = planned_hours(forecast_qty, smv_minutes, category)
    if planned is None:
        return None
    return {"seven_percent_planned": f"{planned:.2f}", "smv_hours": float(planned)}


def plan_after_edit(
    old_category, old_qty, old_smv, new_category, new_qty, new_smv
) -> Optional[dict]:
    """The plan to store after an edit, or None to leave the saved values alone.

    Recalculated only when the category, the forecast qty or the SMV really changed, so editing
    other fields never rewrites an old style. If it cannot be calculated, the saved values are
    kept instead of being wiped.
    """
    unchanged = (
        normalize_category(old_category) == normalize_category(new_category)
        and (old_qty or "").strip() == (new_qty or "").strip()
        and old_smv == new_smv
    )
    if unchanged:
        return None
    return plan_values(new_qty, new_smv, new_category)