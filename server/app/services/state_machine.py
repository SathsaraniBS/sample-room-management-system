"""Style status rules. Pure functions: they decide, the caller writes to the DB."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .time_calc import DOWNTIME, WORK, Segment, open_segment

PENDING = "PENDING"
ONGOING = "ONGOING"
COMPLETED = "COMPLETED"

START, PAUSE, RESUME = "start", "pause", "resume"
DOWNTIME_START, DOWNTIME_END = "downtime_start", "downtime_end"
COMPLETE, REOPEN = "complete", "reopen"


class TransitionError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


@dataclass(frozen=True)
class Plan:
    """What the caller must do. noop=True means 'already in that state, do nothing'."""
    new_status: str
    close_open_segment: bool = False
    open_segment_kind: Optional[str] = None
    set_handed_over: bool = False
    set_completed: bool = False
    clear_completed: bool = False
    noop: bool = False


def plan_action(
    action: str,
    *,
    status: str,
    segments: list[Segment],
    operator_id: Optional[str],
    ongoing_count_for_operator: int = 0,
    max_ongoing_per_operator: int = 1,
    is_privileged: bool = False,
    reason: Optional[str] = None,
) -> Plan:
    opened = open_segment(segments)
    noop = Plan(new_status=status, noop=True)

    def need_ongoing() -> None:
        if status != ONGOING:
            raise TransitionError(
                "INVALID_TRANSITION", f"'{action}' needs an ONGOING style, but it is {status}."
            )

    if action == START:
        if status == ONGOING:
            return noop
        if status != PENDING:
            raise TransitionError("INVALID_TRANSITION", f"Cannot start a {status} style.")
        if not operator_id:
            raise TransitionError("OPERATOR_REQUIRED", "Assign an operator first.", 400)
        if ongoing_count_for_operator >= max_ongoing_per_operator:
            raise TransitionError("OPERATOR_BUSY", "This operator already has the maximum ongoing styles.")
        return Plan(ONGOING, open_segment_kind=WORK, set_handed_over=True)

    if action == PAUSE:
        need_ongoing()
        if opened is None:
            return noop
        if opened.kind == DOWNTIME:
            raise TransitionError("IN_DOWNTIME", "End the downtime before pausing.")
        return Plan(ONGOING, close_open_segment=True)

    if action == RESUME:
        need_ongoing()
        if opened is None:
            return Plan(ONGOING, open_segment_kind=WORK)
        if opened.kind == WORK:
            return noop
        raise TransitionError("IN_DOWNTIME", "End the downtime to resume work.")

    if action == DOWNTIME_START:
        need_ongoing()
        if opened is not None and opened.kind == DOWNTIME:
            return noop
        return Plan(ONGOING, close_open_segment=opened is not None, open_segment_kind=DOWNTIME)

    if action == DOWNTIME_END:
        need_ongoing()
        if opened is None:
            raise TransitionError("NOT_IN_DOWNTIME", "The style is paused, not in downtime.")
        if opened.kind == WORK:
            return noop
        return Plan(ONGOING, close_open_segment=True, open_segment_kind=WORK)

    if action == COMPLETE:
        if status == COMPLETED:
            return noop
        need_ongoing()
        return Plan(COMPLETED, close_open_segment=opened is not None, set_completed=True)

    if action == REOPEN:
        if status != COMPLETED:
            raise TransitionError("INVALID_TRANSITION", "Only a COMPLETED style can be reopened.")
        if not is_privileged:
            raise TransitionError("FORBIDDEN_ROLE", "Only an admin can reopen a style.", 403)
        if not reason or not reason.strip():
            raise TransitionError("REASON_REQUIRED", "A reason is required to reopen.", 400)
        return Plan(PENDING, clear_completed=True)

    raise TransitionError("UNKNOWN_ACTION", f"Unknown action '{action}'.", 400)