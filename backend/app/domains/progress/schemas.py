from datetime import date
from typing import Literal

from pydantic import BaseModel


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
    day_type: Literal["build", "deep", "recover", "maintain"] | None = None
    quality: ProgressDayQuality
    caption: str | None = None
    wins: list[str]
    challenge: str | None = None


class TransformationCalendarResponse(BaseModel):
    goal: ProgressGoal | None
    fronts: list[ProgressFront]
    summary: ProgressSummary
    days: list[ProgressDay]
    weekly_wins: list[ProgressWin]
    recovery_notes: list[ProgressRecoveryNote]

