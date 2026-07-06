"""Pydantic schemas for the planner domain.

Defines request/response models for slot CRUD (Plan 01) and the DayPlan boundary
output (consumed by Plan 02's compute_day, Phase 10 UI, Phase 11 LLM, Phase 12 Telegram).
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LifeArea = Literal["work", "personal"]
MissedReason = Literal[
    "tired",
    "interrupted",
    "avoiding",
    "unclear_what_to_do",
    "chose_something_else",
]
SessionStatus = Literal["planned", "done", "missed", "cancelled"]

# --- Response schemas ---


class TaskSummaryOut(BaseModel):
    id: str
    title: str
    priority: int
    life_area: LifeArea
    effort_category: str | None
    goal_id: str | None
    due_date: date | None
    estimated_minutes: int | None
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class GoalSummaryOut(BaseModel):
    id: str
    name: str
    life_area: LifeArea
    status: str

    model_config = ConfigDict(from_attributes=True)


class RealityOpen(BaseModel):
    at: str
    label: str
    duration_seconds: int
    big: bool


class RealityBlock(BaseModel):
    opens: list[RealityOpen]
    small_count: int
    small_seconds: int
    big_count: int
    big_seconds: int
    total_lost_seconds: int
    total_opens: int
    focused_seconds: int
    planned_seconds: int


class TimeBlockOut(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    block_type: Literal["task", "focus", "break", "personal", "meeting"]
    life_area: LifeArea
    source: Literal["manual", "ai", "telegram"]
    status: SessionStatus
    effort_category: str | None
    notes: str | None
    goal: GoalSummaryOut | None = None
    tasks: list[TaskSummaryOut]
    feedback: "SessionFeedbackOut | None" = None
    reality: "RealityBlock | None" = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("starts_at", "ends_at", mode="after")
    @classmethod
    def ensure_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            from datetime import UTC

            return v.replace(tzinfo=UTC)
        return v.astimezone(UTC)


class SessionFeedbackOut(BaseModel):
    id: str
    time_block_id: str
    focus_rating: int | None
    work_rating: int | None
    missed_reason: MissedReason | None
    note: str | None
    learning_id: str | None

    model_config = ConfigDict(from_attributes=True)


# --- Request schemas ---


class SlotCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    block_type: Literal["task", "focus", "break", "personal", "meeting"]
    life_area: LifeArea | None = None
    source: Literal["manual", "ai", "telegram"] = "manual"
    starts_at: datetime
    ends_at: datetime
    effort_category: (
        Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None
    ) = None
    notes: str | None = None
    task_ids: list[str] = Field(default_factory=list)
    goal_id: str | None = None


class SlotUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    block_type: Literal["task", "focus", "break", "personal", "meeting"] | None = None
    life_area: LifeArea | None = None
    effort_category: (
        Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None
    ) = None
    notes: str | None = None
    task_ids: list[str] | None = None
    goal_id: str | None = None


class SessionFeedbackCreate(BaseModel):
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    missed_reason: MissedReason | None = None
    note: str | None = Field(default=None, max_length=4000)


class SessionFeedbackUpdate(BaseModel):
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    missed_reason: MissedReason | None = None
    note: str | None = Field(default=None, max_length=4000)


# --- Guideline progress schemas (consumed by compute_day in Plan 02) ---


class TimeBudgetProgress(BaseModel):
    category: str
    target_minutes: int
    period: Literal["daily", "weekly"]
    current_minutes: float
    week_start: date | None = None
    days_elapsed: int | None = None
    days_remaining: int | None = None


class RuleProgress(BaseModel):
    type: Literal["no_meetings_before", "no_meetings_after", "protect_block"]
    start_time: str | None = None
    end_time: str | None = None


class GenericProgress(BaseModel):
    text: str


class RuleViolation(BaseModel):
    gcal_event_id: str | None = None
    time_block_id: str | None = None
    summary: str
    reason: str


class GuidelineProgressOut(BaseModel):
    guideline_id: str
    kind: Literal["time_budget", "rule", "generic"]
    is_hard: bool
    dow_applies_today: bool
    time_budget: TimeBudgetProgress | None = None
    rule: RuleProgress | None = None
    generic: GenericProgress | None = None
    rule_violations: list[RuleViolation] = Field(default_factory=list)


# --- DayPlan boundary output (D-01, D-02) ---


class DigitalWellbeingTotalsOut(BaseModel):
    lost_minutes: int
    opens: int


class DigitalWellbeingSegmentOut(BaseModel):
    start: datetime
    end: datetime
    label: str
    opens: int
    active_minutes: int
    category: str
    overlaps_planned_focus: bool


class DigitalWellbeingOut(BaseModel):
    totals: DigitalWellbeingTotalsOut
    segments: list[DigitalWellbeingSegmentOut]
    top_distractions: list[dict]
    focus_block_compliance: list[dict]


class DayPlan(BaseModel):
    date: date
    scheduled_blocks: list[TimeBlockOut]
    gcal_events: list[dict]
    unscheduled_tasks: list[TaskSummaryOut]
    guidelines: list[GuidelineProgressOut]
    digital_wellbeing: DigitalWellbeingOut


TimeBlockOut.model_rebuild()
