from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class ProgressGoal(BaseModel):
    id: str
    name: str
    start_date: date
    deadline: date | None = None


class ProgressFront(BaseModel):
    id: str
    name: str
    icon: str


class ProgressSummary(BaseModel):
    days_with_proof: int
    multi_front_days: int
    recovery_days: int
    protected_focus_minutes: int


class ProgressWin(BaseModel):
    front_id: str
    title: str
    body: str


class ProgressRecoveryNote(BaseModel):
    date: date
    body: str


class ProgressDayQuality(BaseModel):
    goal_evidence: bool
    plan_integrity: bool
    focus_depth: bool
    recovery: bool


class ProgressDay(BaseModel):
    date: date
    front_ids: list[str]
    quality: ProgressDayQuality
    caption: str | None = None
    wins: list[str]
    challenge: str | None = None


class CommitmentDayState(BaseModel):
    date: date
    state: str


class ProgressCommitment(BaseModel):
    """A goal-linked repeating task, with per-day states for the calendar window.

    Additive to the calendar response (#263): the day detail reads a day's state
    straight from this block, so selecting a day costs no extra request.

    The three week fields are the commitments read's values passed through
    untouched (#277): a quota's target/done are its period's numbers, so the
    day-detail copy needs no label parsing. They default for older payloads.
    ``period`` is the additive unit (``week`` or ``month``) the copy words, so a
    monthly quota reads "2 of 3 this month" instead of borrowing "this week".
    """

    series_id: str
    goal_id: str
    title: str
    cadence: str
    cadence_kind: str = "date_set"
    period: str = "week"
    planned_this_week: int = 0
    done_this_week: int = 0
    stopped_at: date | None = None
    states: list[CommitmentDayState] = Field(default_factory=list)


class TransformationCalendarResponse(BaseModel):
    goal: ProgressGoal | None
    fronts: list[ProgressFront]
    summary: ProgressSummary
    days: list[ProgressDay]
    weekly_wins: list[ProgressWin]
    recovery_notes: list[ProgressRecoveryNote]
    commitments: list[ProgressCommitment] = Field(default_factory=list)


# --- goal history (#554) -----------------------------------------------------
# The Goals page's History and Progress notes read. Replaces the transformation
# calendar above, which #554 T2 deletes along with its per-day quality signals.


class GoalHistoryDoneItem(BaseModel):
    """One thing done on one day for a goal or one of its descendants.

    ``kind == "habit"``: a goal-linked recurring task whose commitments state for
    that date is ``done`` (the same counting contract as the habit marks:
    ``list_goal_commitments``), one item per habit per day; ``series_id`` is set.
    ``kind == "task"``: a one-off task (``series_id IS NULL``) linked to the goal
    or a descendant, done, bucketed by the user-local date of ``completed_at``;
    ``task_id`` is set.
    """

    kind: Literal["habit", "task"]
    title: str
    goal_id: str
    goal_name: str
    series_id: str | None = None
    task_id: str | None = None


class GoalHistoryDay(BaseModel):
    """One local date in the requested window; a day after today has no items."""

    date: date
    done: list[GoalHistoryDoneItem] = Field(default_factory=list)


class GoalHistoryNote(BaseModel):
    """One progress note of the goal or a descendant (all dates, newest first)."""

    id: str
    goal_id: str
    goal_name: str
    date: date
    note: str
    sentiment: int


class GoalHistoryResponse(BaseModel):
    """``GET /api/progress/goal-history?goal_id&start&end``.

    ``goal_id`` is any goal the user owns (any status; a sub-goal too). The
    window ``[start, end]`` is inclusive local dates, defaulting to the user's
    current local month. ``days`` has one entry per date in the window; the goal
    rolls up all of its descendant goals. ``notes`` is NOT limited to the
    window: it is every progress note of the goal and its descendants.
    """

    goal_id: str
    start: date
    end: date
    days: list[GoalHistoryDay]
    notes: list[GoalHistoryNote]
