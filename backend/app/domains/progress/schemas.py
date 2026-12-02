from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# --- goal history (#554) -----------------------------------------------------
# The Goals page's History and Progress notes read.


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
