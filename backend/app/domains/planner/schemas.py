"""Pydantic schemas for the planner domain.

Defines request/response models for slot CRUD (Plan 01) and the DayPlan boundary
output (consumed by Plan 02's compute_day, Phase 10 UI, Phase 11 LLM, Phase 12 Telegram).
"""

from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domains.tasks.schemas import CompletedMatchContext, QuotaCard

LifeArea = Literal["work", "personal"]
#: The two kinds of slot: a focus block (anything the day asks of you) and a
#: meeting (a fixed-time block that is not work you keep or drop).
BlockType = Literal["focus", "meeting"]
RecurrenceFreq = Literal["daily", "weekly", "monthly"]
RecurrenceScope = Literal["this", "following", "all"]
SessionStatus = Literal["planned", "in_progress", "done", "cancelled"]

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


class RecurrenceInput(BaseModel):
    freq: RecurrenceFreq
    interval: int = Field(default=1, ge=1, le=52)
    weekdays: list[int] = Field(default_factory=list)
    month_day: int | None = Field(default=None, ge=1, le=31)
    until: date | None = None
    count: int | None = Field(default=None, ge=1)

    @field_validator("weekdays")
    @classmethod
    def _validate_weekdays(cls, value: list[int]) -> list[int]:
        for day in value:
            if day < 0 or day > 6:
                raise ValueError("weekdays must be 0 (Mon) through 6 (Sun)")
        return sorted(set(value))

    @model_validator(mode="after")
    def _validate_rule(self) -> "RecurrenceInput":
        if self.freq == "weekly" and not self.weekdays:
            raise ValueError("Weekly repeat requires at least one weekday")
        if self.freq == "monthly" and self.month_day is None:
            raise ValueError("Monthly repeat requires month_day")
        return self


class RecurrenceOut(BaseModel):
    freq: RecurrenceFreq
    interval: int
    weekdays: list[int] = Field(default_factory=list)
    month_day: int | None = None
    until: date | None = None
    count: int | None = None
    start_date: date | None = None
    end_date: date | None = None


class TimeBlockOut(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime | None
    block_type: BlockType
    life_area: LifeArea
    # "telegram" is retained for historical rows only; no new slot is written with it.
    source: Literal["manual", "ai", "telegram"]
    status: SessionStatus
    snooze_count: int
    cancellation_reason: str | None
    effort_category: str | None
    notes: str | None
    series_id: str | None = None
    recurrence: RecurrenceOut | None = None
    goal: GoalSummaryOut | None = None
    tasks: list[TaskSummaryOut]
    feedback: "SessionFeedbackOut | None" = None
    reality: "RealityBlock | None" = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("starts_at", "ends_at", mode="after")
    @classmethod
    def ensure_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        if v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v.astimezone(UTC)


class CompletionOut(BaseModel):
    slot: TimeBlockOut
    summary: str
    done_today: int
    planned_today: int
    milestone: str | None = None


class MomentumDayOut(BaseModel):
    date: date
    showed_up: bool


class MomentumSeriesEffortOut(BaseModel):
    series_id: str
    title: str
    cadence: str
    done: int
    planned: int


class MomentumOut(BaseModel):
    date: date
    window_days: int = 7
    days_shown_up: int
    days: list[MomentumDayOut] = Field(default_factory=list)
    series_effort: list[MomentumSeriesEffortOut] = Field(default_factory=list)
    quiet_week: bool = False


class SessionFeedbackOut(BaseModel):
    id: str
    time_block_id: str
    focus_rating: int | None
    work_rating: int | None
    note: str | None
    learning_id: str | None

    model_config = ConfigDict(from_attributes=True)


# --- Request schemas ---


class SlotCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    block_type: BlockType
    life_area: LifeArea | None = None
    source: Literal["manual", "ai"] = "manual"
    starts_at: datetime
    ends_at: datetime
    effort_category: (
        Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None
    ) = None
    notes: str | None = None
    task_ids: list[str] = Field(default_factory=list)
    goal_id: str | None = None
    recurrence: RecurrenceInput | None = None


class SlotUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    block_type: BlockType | None = None
    life_area: LifeArea | None = None
    effort_category: (
        Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None
    ) = None
    notes: str | None = None
    task_ids: list[str] | None = None
    goal_id: str | None = None
    recurrence: RecurrenceInput | None = None
    scope: RecurrenceScope | None = None
    clear_recurrence: bool = False
    occurrence_date: date | None = None


class SessionFeedbackCreate(BaseModel):
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=4000)


class SessionFeedbackUpdate(BaseModel):
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=4000)


class SlotCancelRequest(BaseModel):
    """The cancel gesture: an optional reason and the recurrence scope it ends."""

    reason: str | None = Field(default=None, max_length=4000)
    scope: RecurrenceScope | None = None


class SnoozeOut(BaseModel):
    slot: TimeBlockOut
    recommend_replan: bool


# --- Suggested plan (board → Planner handoff) -------------------------------


class SuggestedPlanRequest(BaseModel):
    """The board's handoff request: an optional day and ordered board cards."""

    date: str | None = Field(
        default=None,
        description="Day to suggest for as YYYY-MM-DD. Defaults to the user's today.",
    )
    task_ids: list[str] | None = Field(
        default=None,
        description=(
            "Optional ordered task ids (the board's TODAY order). Present means "
            "narrow to exactly these tasks; absent means the computed day's "
            "unscheduled tasks in their computed order."
        ),
    )


class SuggestedBlockOut(BaseModel):
    """One grey ghost block the Planner may accept into a slot.

    Wall-clock ``HH:MM`` in the user's timezone; the client composes a real
    slot from them once the user accepts. ``block_type`` is always ``focus``.
    """

    starts_at: str = Field(pattern=r"^\d{2}:\d{2}$")
    ends_at: str = Field(pattern=r"^\d{2}:\d{2}$")
    block_type: Literal["focus"] = "focus"
    life_area: LifeArea
    task_ids: list[str] = Field(default_factory=list)


class SuggestedTaskOut(BaseModel):
    """A candidate the packer could not place before the day's end."""

    task_id: str
    reasoning: str


class SuggestedPlanOut(BaseModel):
    """The deterministic suggestion for a day; a read, never a slot write."""

    date: date
    blocks: list[SuggestedBlockOut] = Field(default_factory=list)
    skipped_tasks: list[SuggestedTaskOut] = Field(default_factory=list)


class DeviceTodaySlotOut(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime | None
    block_type: BlockType
    status: SessionStatus
    life_area: LifeArea
    tasks: list["DeviceTaskRefOut"] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class DeviceTaskRefOut(BaseModel):
    """A task attached to a slot, as the check-in screen lists it (#141)."""

    id: str
    title: str

    model_config = ConfigDict(from_attributes=True)


class DeviceTaskOut(CompletedMatchContext):
    """A task due for the Today tab, carrying the life-area chip (#141).

    The additive ``completed_match``/``completed_match_note`` fields are the same
    ADR-0039 context the JWT create route returns (a recently completed
    same-intent task). They are additive only: the shipped Android client keeps
    working untouched and can render the line in a later release.
    """

    id: str
    title: str
    priority: int
    life_area: LifeArea
    status: str
    due_date: date | None
    scheduled_date: date | None
    estimated_minutes: int | None
    effort_category: str | None

    model_config = ConfigDict(from_attributes=True)


class DeviceTaskCreateRequest(BaseModel):
    """The minimal task shape the Today tab's "+ Add task" needs (#141).

    Deliberately smaller than ``tasks.TaskCreate``: the device surface only
    collects a title plus the optional life-area/due/effort fields, and the
    tasks domain fills the rest (priority 3, status defaults, sort rank).
    """

    title: str = Field(min_length=1, max_length=500)
    life_area: LifeArea = "personal"
    due_date: date | None = None
    priority: int = Field(default=3, ge=1, le=5)
    estimated_minutes: int | None = None
    effort_category: (
        Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None
    ) = None


class DeviceTasksOut(BaseModel):
    """The Today tab's day payload: due tasks plus the period's quota cards.

    Additive envelope (#279): the route used to return the bare task list, and
    old APKs already tolerate a `{"tasks": [...]}` wrapper, so the device client
    keeps working across the change. ``quotas`` is the tasks domain's derived
    quota card (``QuotaCard`` — one card shape authority); Today is actionable,
    so met cards are absent here exactly as on the board.
    """

    tasks: list[DeviceTaskOut] = Field(default_factory=list)
    quotas: list[QuotaCard] = Field(default_factory=list)


# --- Guideline progress schemas (consumed by compute_day in Plan 02) ---


class GenericProgress(BaseModel):
    text: str


class RuleViolation(BaseModel):
    gcal_event_id: str | None = None
    time_block_id: str | None = None
    summary: str
    reason: str


class GuidelineProgressOut(BaseModel):
    guideline_id: str
    kind: Literal["generic"]
    is_hard: bool
    dow_applies_today: bool
    generic: GenericProgress
    rule_violations: list[RuleViolation] = Field(default_factory=list)


# --- DayPlan boundary output (D-01, D-02) ---


class DigitalWellbeingSegmentOut(BaseModel):
    start: datetime
    end: datetime
    opens: int
    active_minutes: int
    overlaps_planned_focus: bool


class PlannerFocusSummaryBlockOut(BaseModel):
    id: str
    title: str
    status: Literal["clean", "distracted"]
    distraction_minutes: int


class PlannerFocusSummaryOut(BaseModel):
    required_focus_minutes: int | None = None
    today_focus_minutes: int
    in_block_distraction_minutes: int
    in_block_distraction_opens: int = 0
    blocks: list[PlannerFocusSummaryBlockOut]


class DigitalWellbeingOut(BaseModel):
    segments: list[DigitalWellbeingSegmentOut]
    focus_block_compliance: list[dict]
    focus_summary: PlannerFocusSummaryOut


class DayPlan(BaseModel):
    date: date
    scheduled_blocks: list[TimeBlockOut]
    gcal_events: list[dict]
    unscheduled_tasks: list[TaskSummaryOut]
    guidelines: list[GuidelineProgressOut]
    digital_wellbeing: DigitalWellbeingOut


TimeBlockOut.model_rebuild()
