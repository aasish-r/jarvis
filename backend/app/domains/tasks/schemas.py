from datetime import date, datetime, time
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

LifeArea = Literal["work", "personal"]


class TaskFilter(BaseModel):
    """The one declarative task predicate every read consumes.

    The read layer and the ``tasks.list`` capability share the same value so the
    UI and the Assistant narrow alike.
    """

    status: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    life_area: LifeArea | None = None
    goal_id: str | None = None
    due_after: date | None = None
    due_before: date | None = None
    created_after: date | None = None
    created_before: date | None = None
    scheduled_after: date | None = None
    scheduled_before: date | None = None
    unscheduled: bool | None = None
    recurring: bool | None = None
    """True matches rows that belong to a repeating series, False one-off rows.

    Matched on the read-only series identity, so it is one predicate over the
    same column the response exposes and every task read inherits it.
    """
    query: str | None = Field(
        default=None,
        alias="q",
        validation_alias=AliasChoices("query", "q"),
        serialization_alias="query",
    )
    """Free text matched against the title and description.

    The field (and the Assistant's tool argument) is ``query``; the HTTP query
    param is ``q``. ``validation_alias`` accepts both, the primary ``alias``
    keeps the GET routes documenting ``q``, and ``serialization_alias`` keeps
    every dump (including the ``/filter/parse`` response) on ``query``.
    """
    ids: list[str] | None = None
    """When set, match only these task ids (composed with the other predicates).

    The View Components' bulk actions pass a selection here; an empty list is a
    real predicate that matches nothing.
    """


class RepeatRuleInput(BaseModel):
    """The repeat rule accepted on task create/update.

    Permissive on purpose: field-level consistency (frequency vs. mask/day,
    interval/count positivity, past end dates) is validated by the single task
    dispatcher through the core helper, so every write path returns the same
    clear 4xx instead of a schema error. ``weekdays`` is a Mon-first list of
    indexes; the stored form is the Planner-compatible ``MTWTFSS`` mask.
    """

    freq: str = Field(description="daily, weekly, or monthly.")
    interval: int = Field(default=1, description="Repeat every N periods (minimum 1).")
    weekdays: list[int] | None = Field(
        default=None, description="Weekly only: weekday indexes, Monday=0 through Sunday=6."
    )
    month_day: int | None = Field(default=None, description="Monthly only: day of the month, 1-31.")
    until: date | None = Field(default=None, description="Inclusive last allowed occurrence.")
    count: int | None = Field(default=None, description="Total occurrences allowed (minimum 1).")


class RepeatRule(BaseModel):
    """The repeat rule echoed on a task read and on the series-created response."""

    freq: str
    interval: int
    weekdays: list[int]
    month_day: int | None
    until: date | None
    count: int | None
    start_date: date
    """The anchor's first rule date (the interval grid steps from here)."""


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    priority: int = Field(default=3, ge=1, le=5)
    status: str | None = None
    due_date: date | None = None
    goal_id: str | None = None
    life_area: LifeArea = "personal"
    source_id: str | None = None
    ai_reasoning: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    repeat: RepeatRuleInput | None = None
    # Not a task column: the client sends true only after the user has seen the
    # existing similar task(s) and chosen to create another. The create route
    # consumes it before the write dispatcher sees the payload.
    confirm_similar: bool = False


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    status: str | None = None
    due_date: date | None = None
    goal_id: str | None = None
    life_area: LifeArea | None = None
    source_id: str | None = None
    ai_reasoning: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    repeat: RepeatRuleInput | None = None


class TaskResponse(BaseModel):
    id: str
    user_id: str
    reference_number: int
    title: str
    description: str | None
    priority: int
    status: str
    due_date: date | None
    goal_id: str | None
    goal_name: str | None = None
    life_area: LifeArea
    source_id: str | None
    ai_reasoning: str | None
    estimated_minutes: int | None
    effort_level: str | None
    effort_category: str | None
    scheduled_date: date | None
    scheduled_time: time | None
    completed_at: datetime | None
    deferred_count: int
    sort_rank: int
    comment_count: int = 0
    created_at: datetime
    updated_at: datetime
    # Recurring-task read contract: the internal anchor is never a noun, only
    # these read-only fields ride the ordinary task. ``missed`` is derived from
    # the auto-skip provenance timestamp (user skips stay false).
    series_id: str | None = None
    repeat: RepeatRule | None = None
    repeat_label: str | None = None
    missed: bool = False

    model_config = {"from_attributes": True}


class TaskSeriesCreatedResponse(BaseModel):
    """The documented create response when a series has no occurrence today.

    A future-start rule ("pay rent on the 1st" created on the 20th) creates the
    internal anchor and no task row, so the ordinary ``TaskResponse`` would have
    to invent a future task. This additive payload carries the read-only series
    identity and the first date the series will produce a row instead.
    """

    series_id: str
    repeat: RepeatRule
    repeat_label: str
    first_occurrence_date: date


#: ``POST /api/tasks`` returns today's ordinary task, or the series-created
#: payload when the first rule date is in the future. One-off creates always
#: return the plain ``TaskResponse``, so existing clients are untouched.
TaskCreateResponse = TaskResponse | TaskSeriesCreatedResponse


class ScheduleRequest(BaseModel):
    scheduled_date: date
    scheduled_time: time | None = None


class DeferRequest(BaseModel):
    new_date: date | None = None
    reason: str | None = None


class SkipRequest(BaseModel):
    reason: str | None = None


class ReorderRequest(BaseModel):
    before_task_id: str | None = None
    after_task_id: str | None = None


class TaskEventResponse(BaseModel):
    id: str
    task_id: str
    from_status: str
    to_status: str
    reason: str | None
    metadata: dict | None = Field(None, validation_alias="metadata_json")
    created_at: datetime

    model_config = {"from_attributes": True}


class ParseTaskRequest(BaseModel):
    text: str


class ParseFilterRequest(BaseModel):
    text: str


class ParsedTaskResponse(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    life_area: LifeArea = "personal"
    due_date: date | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    goal_id: str | None = None
    ai_reasoning: str | None = None
    #: Optional repeat rule recognised in the input (T9 #245). Additive: absent
    #: for every sentence without schedule language, exactly as before.
    repeat: RepeatRuleInput | None = None

    @field_validator("repeat", mode="before")
    @classmethod
    def _normalize_repeat(cls, value):
        """Keep the response additive and never fail a parse on a weak repeat.

        The parser already drops unusable rules; this is the wire contract's own
        guard, so a lighter/alternate parser returning explicit nulls (or no
        usable frequency) degrades to "no repeat" instead of a 500 that would
        block quick-add.
        """
        if not isinstance(value, dict):
            return None
        cleaned = {key: item for key, item in value.items() if item is not None}
        return cleaned if cleaned.get("freq") else None


class PlanWeekResponse(BaseModel):
    week_summary: str
    arrangements: list[dict]


class BoardResponse(BaseModel):
    pending_review: list[TaskResponse]
    confirmed: list[TaskResponse]
    scheduled: list[TaskResponse]
    in_progress: list[TaskResponse]
    done: list[TaskResponse]
    skipped: list[TaskResponse]


# --- Whiteboard read (#219) --------------------------------------------------
#
# The board is a view over tasks; these models are the read's wire contract and
# the field names are what the web consumes (`.scratch/whiteboard/spec`).

BoardZone = Literal["today", "this_week", "someday", "crossed_off"]
NoteColor = Literal["cream", "butter", "clay", "sage"]
AddedBy = Literal["user", "assistant"]
OrderMode = Literal["coach", "mine"]


class BoardCard(BaseModel):
    """One task rendered as a board card."""

    task_id: str
    reference: str
    title: str
    zone: BoardZone
    life_area: LifeArea
    estimated_minutes: int | None
    scheduled_date: date | None
    scheduled_time: time | None
    due_date: date | None
    completed_at: datetime | None
    deferred_count: int
    carried_days: int
    board_rank: int | None
    note_color: NoteColor | None
    added_by: AddedBy | None
    #: The quiet repeat badge's human label ("Daily", "Mon, Wed, Fri"), or None
    #: for a one-off/stopped row. The board renders it; the rule itself stays an
    #: internal anchor the card never exposes.
    repeat_label: str | None = None


class CoachOrderEntry(BaseModel):
    """One SOMEDAY card's place in Coach order, with its one-line reason."""

    task_id: str
    reason: str


class BoardZones(BaseModel):
    today: list[BoardCard] = Field(default_factory=list)
    this_week: list[BoardCard] = Field(default_factory=list)
    someday: list[BoardCard] = Field(default_factory=list)
    crossed_off: list[BoardCard] = Field(default_factory=list)


class BoardCounts(BaseModel):
    today: int = 0
    this_week: int = 0
    someday: int = 0
    crossed_off: int = 0


class WhiteboardRead(BaseModel):
    """The four zones, counts, carried markers and the drawer's order."""

    date: date
    order_mode: OrderMode
    zones: BoardZones
    counts: BoardCounts
    coach_order: list[CoachOrderEntry] | None = None


class InsightResponse(BaseModel):
    type: str
    severity: str
    message: str
    detail: str | None = None
    task_id: str | None = None
    date: str | None = None
