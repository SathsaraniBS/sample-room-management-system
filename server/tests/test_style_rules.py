import pytest

from app.services.style_rules import (
    normalize_category,
    plan_after_edit,
    plan_values,
    planned_hours,
    sah_hours,
)


def hours(qty, smv, category="development"):
    sah, planned = sah_hours(qty, smv), planned_hours(qty, smv, category)
    return (None if sah is None else str(sah), None if planned is None else str(planned))


def test_matches_the_excel_sheet():
    # Forecast Qty, SMV (minutes) -> SAH and "Planning with 7%" of SAMPLE ROOM - NOVEMBER.xlsx
    assert hours("3", 8.5) == ("0.425", "6.07")  # Stoma Knicker
    assert hours("5", 15.3) == ("1.275", "18.21")  # Trizone
    assert hours("10", 30.09) == ("5.015", "71.64")  # goal seal
    assert hours("20", 11.7) == ("3.900", "55.71")  # WT sample
    assert hours("3", 11.1) == ("0.555", "7.93")  # Airmesh boxer 2nd Fit


def test_bulk_uses_15_percent():
    assert hours("3", 8.5, "bulk") == ("0.425", "2.83")
    assert hours("5", 15.3, "bulk") == ("1.275", "8.50")


def test_quantity_may_have_commas():
    assert hours("1,000", 2) == ("33.333", "476.19")


@pytest.mark.parametrize("qty,smv", [(None, 8.5), ("", 8.5), ("abc", 8.5), ("0", 8.5), ("8 each size", 8.5),
                                      ("3", None), ("3", 0), ("3", -1), ("3", "abc"), ("3", True)])
def test_no_plan_without_a_valid_qty_and_smv(qty, smv):
    assert planned_hours(qty, smv, "development") is None
    assert plan_values(qty, smv, "development") is None


def test_plan_values_feed_the_countdown():
    assert plan_values("3", 8.5, "development") == {"seven_percent_planned": "6.07", "smv_hours": 6.07}
    assert plan_values("3", 8.5, "bulk") == {"seven_percent_planned": "2.83", "smv_hours": 2.83}


def test_normalize_category():
    assert normalize_category(None) == "development"
    assert normalize_category(" Bulk ") == "bulk"
    with pytest.raises(ValueError):
        normalize_category("sample")


def test_edit_recalculates_only_when_something_changed():
    same = plan_after_edit("development", "3", 8.5, "development", "3", 8.5)
    assert same is None
    assert plan_after_edit("development", "3", 8.5, "bulk", "3", 8.5)["seven_percent_planned"] == "2.83"
    assert plan_after_edit("development", "3", 8.5, "development", "5", 8.5)["seven_percent_planned"] == "10.12"
    assert plan_after_edit("development", "3", 8.5, "development", "3", 10)["seven_percent_planned"] == "7.14"


def test_edit_keeps_saved_values_when_it_cannot_be_calculated():
    # an older style with no SMV (minutes): switching category must not wipe its planned hours
    assert plan_after_edit("development", "3", None, "bulk", "3", None) is None
    assert plan_after_edit("development", "3", 8.5, "development", "3", None) is None