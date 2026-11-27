import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.services import incentive as inc
from app.services import state_machine as sm
from app.services.cycle import PLANT_TZ, cycle_bounds, cycle_label, plant_day
from app.services.time_calc import DOWNTIME, WORK, Segment, snapshot, work_seconds

T0 = datetime(2026, 11, 18, 9, 0, tzinfo=PLANT_TZ)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


# ---------- cycle ----------
def test_cycle_contains_now():
    start, end = cycle_bounds(datetime(2026, 11, 18, 23, 34, tzinfo=PLANT_TZ))
    assert start == datetime(2026, 10, 24, 20, 0, tzinfo=PLANT_TZ)
    assert end == datetime(2026, 11, 24, 20, 0, tzinfo=PLANT_TZ)


def test_cycle_rollover_boundary():
    before = cycle_bounds(datetime(2026, 11, 24, 19, 59, 59, tzinfo=PLANT_TZ))[0]
    after = cycle_bounds(datetime(2026, 11, 24, 20, 0, 0, tzinfo=PLANT_TZ))[0]
    assert before.month == 10 and after.month == 11


def test_cycle_year_wrap():
    start, end = cycle_bounds(datetime(2027, 1, 10, 12, 0, tzinfo=PLANT_TZ))
    assert (start.year, start.month) == (2026, 12)
    assert (end.year, end.month) == (2027, 1)


def test_cycle_label_shows_25th_to_24th():
    assert cycle_label(datetime(2026, 11, 18, tzinfo=PLANT_TZ)) == "25 Oct 2026 - 24 Nov 2026"


def test_plant_day_uses_colombo_not_utc():
    utc = datetime(2026, 11, 18, 19, 0, tzinfo=timezone.utc)  # 00:30 next day in Colombo
    assert plant_day(utc).day == 19


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        cycle_bounds(datetime(2026, 11, 18))


# ---------- time ----------
def test_work_seconds_closed_plus_open():
    segs = [Segment(WORK, at(0), at(600)), Segment(WORK, at(700), None)]
    assert work_seconds(segs, at(800)) == 700


def test_snapshot_running_and_remaining():
    s = snapshot(10, [Segment(WORK, at(0), None)], at(100))
    assert s.state == "RUNNING" and s.smv_remaining_seconds == 500 and not s.is_overrun


def test_snapshot_overrun_is_flagged_not_clamped_away():
    s = snapshot(1, [Segment(WORK, at(0), None)], at(90))
    assert s.state == "SMV_COMPLETE" and s.is_overrun and s.overrun_seconds == 30
    assert s.smv_remaining_seconds == 0


def test_snapshot_paused_downtime_and_no_smv():
    assert snapshot(10, [Segment(WORK, at(0), at(5))], at(9)).state == "PAUSED"
    assert snapshot(10, [Segment(DOWNTIME, at(0), None)], at(9)).state == "DOWNTIME"
    assert snapshot(None, [Segment(WORK, at(0), None)], at(9)).state == "SMV_NOT_SET"
    assert snapshot(0, [Segment(WORK, at(0), None)], at(9)).state == "SMV_NOT_SET"


def test_downtime_does_not_consume_smv():
    segs = [Segment(WORK, at(0), at(60)), Segment(DOWNTIME, at(60), at(360)), Segment(WORK, at(360), None)]
    s = snapshot(10, segs, at(420))
    assert s.work_seconds == 120 and s.downtime_seconds == 300


# ---------- state machine ----------
def plan(action, status, segs=(), **kw):
    kw.setdefault("operator_id", "op1")
    return sm.plan_action(action, status=status, segments=list(segs), **kw)


def test_start_requires_operator():
    with pytest.raises(sm.TransitionError) as e:
        plan("start", "PENDING", operator_id=None)
    assert e.value.code == "OPERATOR_REQUIRED" and e.value.http_status == 400


def test_start_respects_operator_limit():
    with pytest.raises(sm.TransitionError) as e:
        plan("start", "PENDING", ongoing_count_for_operator=1)
    assert e.value.code == "OPERATOR_BUSY"
    assert plan("start", "PENDING", ongoing_count_for_operator=1, max_ongoing_per_operator=2).new_status == "ONGOING"


def test_start_is_idempotent_and_blocks_completed():
    assert plan("start", "ONGOING").noop
    with pytest.raises(sm.TransitionError):
        plan("start", "COMPLETED")


def test_pause_resume_cycle_and_idempotency():
    work = [Segment(WORK, at(0), None)]
    p = plan("pause", "ONGOING", work)
    assert p.close_open_segment and p.open_segment_kind is None
    assert plan("pause", "ONGOING", [Segment(WORK, at(0), at(5))]).noop
    r = plan("resume", "ONGOING", [Segment(WORK, at(0), at(5))])
    assert r.open_segment_kind == WORK
    assert plan("resume", "ONGOING", work).noop


def test_downtime_flow():
    work = [Segment(WORK, at(0), None)]
    d = plan("downtime_start", "ONGOING", work)
    assert d.close_open_segment and d.open_segment_kind == DOWNTIME
    down = [Segment(DOWNTIME, at(0), None)]
    assert plan("downtime_start", "ONGOING", down).noop
    e = plan("downtime_end", "ONGOING", down)
    assert e.close_open_segment and e.open_segment_kind == WORK
    with pytest.raises(sm.TransitionError) as err:
        plan("pause", "ONGOING", down)
    assert err.value.code == "IN_DOWNTIME"
    with pytest.raises(sm.TransitionError) as err:
        plan("downtime_end", "ONGOING", [])
    assert err.value.code == "NOT_IN_DOWNTIME"


def test_complete_rules():
    p = plan("complete", "ONGOING", [Segment(WORK, at(0), None)])
    assert p.new_status == "COMPLETED" and p.close_open_segment and p.set_completed
    assert plan("complete", "COMPLETED").noop
    with pytest.raises(sm.TransitionError):
        plan("complete", "PENDING")


def test_reopen_rules():
    with pytest.raises(sm.TransitionError) as e:
        plan("reopen", "COMPLETED", is_privileged=False, reason="x")
    assert e.value.code == "FORBIDDEN_ROLE" and e.value.http_status == 403
    with pytest.raises(sm.TransitionError) as e:
        plan("reopen", "COMPLETED", is_privileged=True, reason="  ")
    assert e.value.code == "REASON_REQUIRED"
    with pytest.raises(sm.TransitionError):
        plan("reopen", "PENDING", is_privileged=True, reason="x")
    p = plan("reopen", "COMPLETED", is_privileged=True, reason="wrong SMV")
    assert p.new_status == "PENDING" and p.clear_completed


# ---------- incentive ----------
def load_slabs():
    rows = csv.DictReader(open(Path(__file__).parents[1] / "data" / "incentive_slabs.csv"))
    return [
        inc.Slab(
            r["category"], D(r["min_eff"]), D(r["max_eff"]) if r["max_eff"] else None,
            D(r["rate_crit_1"]), D(r["rate_crit_1_5"]), D(r["rate_crit_2"]), r["rating_label"],
        )
        for r in rows
    ]


SLABS = load_slabs()


@pytest.mark.parametrize(
    "eff,crit,expected",
    [
        ("3.99", "1", None),   # below lowest slab -> nothing
        ("4.00", "2", "240"),
        ("4.99", "1", "240"),
        ("5.00", "1", "225"),  # boundary belongs to the upper slab
        ("5.00", "2", "275"),
        ("9.99", "1.5", "400"),
        ("10", "2", "450"),
        ("250", "1", "400"),   # open-ended top slab
    ],
)
def test_sample_slab_boundaries(eff, crit, expected):
    slab = inc.find_slab(SLABS, "SAMPLE", D(eff))
    got = inc.rate_for(slab, D(crit)) if slab else None
    assert got == (D(expected) if expected else None)


def test_bulk_slabs():
    assert inc.find_slab(SLABS, "BULK", D("4.99")) is None
    assert inc.rate_for(inc.find_slab(SLABS, "BULK", D("5")), D("1")) == 200
    assert inc.rate_for(inc.find_slab(SLABS, "BULK", D("11")), D("2")) == 475


@pytest.mark.parametrize("avg,expected", [("1", "1"), ("1.24", "1"), ("1.25", "1.5"), ("1.74", "1.5"), ("1.75", "2"), ("2", "2")])
def test_crit_snapping(avg, expected):
    assert inc.snap_crit(D(avg)) == D(expected)


def day_style(i, smv, work_min, crit="1", cat="SAMPLE"):
    return inc.DayStyle(str(i), D(smv), D(work_min) * 60, D(crit), cat)


def test_compute_day_breakdown():
    # earned 60 min, actual 1000 min -> eff 6% -> SAMPLE 6-7 slab, crit 1 -> 250
    r = inc.compute_day([day_style(1, 20, 400), day_style(2, 40, 600)], SLABS, D(540))
    assert r.efficiency_pct == D(6) and r.amount == D(250) and r.rating_label == "R4-R6"
    assert r.style_shares["2"] == D(40) / D(60)


def test_compute_day_category_majority_and_crit_weighting():
    styles = [day_style(1, 30, 300, "2", "BULK"), day_style(2, 10, 100, "1", "BULK"), day_style(3, 10, 100, "1", "SAMPLE")]
    r = inc.compute_day(styles, SLABS, D(540))
    assert r.category == "BULK"
    assert r.avg_crit == D("1.6") and r.snapped_crit == D("1.5")


def test_compute_day_nothing_to_pay():
    assert inc.compute_day([], SLABS, D(540)) is None
    assert inc.compute_day([day_style(1, 0, 10)], SLABS, D(540)) is None


def test_zero_actual_uses_shift_minutes():
    r = inc.compute_day([day_style(1, 54, 0)], SLABS, D(540))
    assert r.efficiency_pct == D(10)
    