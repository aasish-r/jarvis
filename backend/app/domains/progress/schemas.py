from datetime import date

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
    """

    series_id: str
    goal_id: str
    title: str
    cadence: str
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
