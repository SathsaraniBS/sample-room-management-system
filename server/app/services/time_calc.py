"""Timer maths. Everything is derived from segments; nothing is a running counter."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

WORK = "WORK"
DOWNTIME = "DOWNTIME"

RUNNING = "RUNNING"
PAUSED = "PAUSED"
DOWNTIME_STATE = "DOWNTIME"
SMV_NOT_SET = "SMV_NOT_SET"
SMV_COMPLETE = "SMV_COMPLETE"


@dataclass(frozen=True)
class Segment:
    kind: str
    started_at: datetime
    ended_at: Optional[datetime] = None  # None = still open


def _sum_seconds(segments: Iterable[Segment], kind: str, now: datetime) -> float:
    total = 0.0
    for s in segments:
        if s.kind != kind:
            continue
        end = s.ended_at or now
        total += max(0.0, (end - s.started_at).total_seconds())
    return total


def work_seconds(segments: Iterable[Segment], now: datetime) -> float:
    return _sum_seconds(segments, WORK, now)


def downtime_seconds(segments: Iterable[Segment], now: datetime) -> float:
    return _sum_seconds(segments, DOWNTIME, now)


def open_segment(segments: Iterable[Segment]) -> Optional[Segment]:
    for s in segments:
        if s.ended_at is None:
            return s
    return None


@dataclass(frozen=True)
class TimerSnapshot:
    state: str
    smv_total_seconds: float
    work_seconds: float
    downtime_seconds: float
    smv_remaining_seconds: float
    is_overrun: bool
    overrun_seconds: float


def snapshot(
    smv_minutes: Optional[float], segments: list[Segment], now: datetime
) -> TimerSnapshot:
    """Timer view of a style that is ONGOING."""
    total = float(smv_minutes) * 60 if smv_minutes and smv_minutes > 0 else 0.0
    work = work_seconds(segments, now)
    down = downtime_seconds(segments, now)
    opened = open_segment(segments)

    if opened is not None and opened.kind == DOWNTIME:
        state = DOWNTIME_STATE
    elif total <= 0:
        state = SMV_NOT_SET
    elif opened is None:
        state = PAUSED
    elif work >= total:
        state = SMV_COMPLETE
    else:
        state = RUNNING

    return TimerSnapshot(
        state=state,
        smv_total_seconds=total,
        work_seconds=work,
        downtime_seconds=down,
        smv_remaining_seconds=max(0.0, total - work),
        is_overrun=total > 0 and work > total,
        overrun_seconds=max(0.0, work - total) if total > 0 else 0.0,
    )