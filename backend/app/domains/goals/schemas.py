from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

LifeArea = Literal["work", "personal"]
#: Mirrors ``GOAL_MEASURES`` in ``models.py``: what the goal's progress is read from.
GoalMeasure = Literal["weight", "sleep", "steps", "workouts", "kcal"]
#: How a commitment's schedule is expressed: a fixed date set or a quota
#: ("N times a week, any day"). A quota names no day, so its row reads only
#: ``done``/``not_planned`` days and has no weekday label.
CadenceKind = Literal["date_set", "quota"]


class GoalCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    why: str = ""
    category: str = "general"
    life_area: LifeArea = "personal"
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    measure: GoalMeasure | None = None
    deadline: date | None = None


class GoalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    why: str | None = None
    category: str | None = None
    life_area: LifeArea | None = None
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float | None = None
    measure: GoalMeasure | None = None
    deadline: date | None = None
    status: str | None = None


class CommitmentDayState(BaseModel):
    """One planned day's state for a commitment (user-local ISO date)."""

    date: date
    state: str


class GoalCommitment(BaseModel):
    """A goal-linked repeating task, as of one week (#263).

    A commitment is a view over an ordinary ``TaskSeries`` plus its occurrence
    rows, so this model mirrors the domain read and stores nothing. Additive on
    the goal payload: older responses simply omit it.
    """

    series_id: str
    goal_id: str
    title: str
    cadence: str
    #: Additive (older payloads omit it): ``date_set`` for a fixed-day rule,
    #: ``quota`` for "N times a week, any day".
    cadence_kind: CadenceKind = "date_set"
    #: Additive: the quota's own period (``week``/``month``). A date-set row's
    #: counts are weekly, so it reads ``week``.
    period: str = "week"
    since: date
    stopped_at: date | None = None
    planned_this_week: int
    done_this_week: int
    left_this_week: int
    states: list[CommitmentDayState] = Field(default_factory=list)
    #: Additive (#310): the current rule, so the habit row's edit affordance can
    #: open the one repeat editor even when today has no occurrence row to read.
    repeat: dict | None = None


class GoalResponse(BaseModel):
    id: str
    name: str
    description: str
    why: str
    category: str
    life_area: LifeArea
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float
    measure: GoalMeasure | None = None
    deadline: date | None = None
    status: str
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    #: Populated by the list route only; single-goal responses omit it.
    commitments: list[GoalCommitment] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class GoalStatusUpdate(BaseModel):
    status: Literal["active", "inactive", "completed"]


class GoalProgressCreate(BaseModel):
    note: str
    sentiment: int = 3
    date: date


class GoalProgressResponse(BaseModel):
    id: str
    goal_id: str
    note: str
    sentiment: int
    status: str
    date: date
    created_at: datetime

    model_config = {"from_attributes": True}
