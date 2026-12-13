from datetime import date, datetime, time
from typing import TYPE_CHECKING, Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

from app.ai.task_similarity import SimilarTaskSummary

if TYPE_CHECKING:
    from app.domains.tasks.quota import QuotaStatus

LifeArea = Literal["work", "personal"]


class CompletedMatchContext(BaseModel):
    """Create-route context: a same-intent task the user completed recently.

    ADR-0039 as amended: an **open** match still gates the create and never
    reaches this payload; a match the user **completed** inside the lookback
    window is context only, because a new task is the default for an intentional
    repeat. ``completed_match_note`` is the service's one copy string
    ("Completed 3 days ago — repeat it or create a new task?"), so every surface
    reads the same sentence. Ordinary task reads leave both fields null.
    """

    completed_match: SimilarTaskSummary | None = None
    completed_match_note: str | None = None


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

    #: ``date_set`` (default) names dates; ``quota`` is "N times a period, any
    #: day" and derives no date at all (#272).
    cadence: str | None = Field(default=None, description="date_set or quota.")
    period: str | None = Field(default=None, description="Quota period: week or month.")
    target_count: int | None = Field(
        default=None,
        description="Quota: completions per period (week 1-7, month 1-31).",
    )
    freq: str = Field(default="weekly", description="daily, weekly, or monthly.")
    interval: int = Field(default=1, description="Every N periods.")
    weekdays: list[int] | None = Field(default=None, description="Weekly: Mon=0 through Sun=6.")
    month_day: int | None = Field(default=None, description="Monthly: day 1-31.")
    until: date | None = Field(default=None, description="Last occurrence allowed.")
    count: int | None = Field(default=None, description="Occurrences allowed.")


class RepeatRule(BaseModel):
    """The repeat rule echoed on a task read and on the series-created response."""

    cadence: str = "date_set"
    period: str | None = None
    target_count: int | None = None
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


class TaskResponse(CompletedMatchContext):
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
    #: A quota log row's completed-session count (one row per local day). The
    #: log route accepts and returns it; every other task reads null.
    count: int | None = None

    model_config = {"from_attributes": True}


class TaskSeriesCreatedResponse(CompletedMatchContext):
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


class TaskQuotaCreatedResponse(CompletedMatchContext):
    """The documented create response for a quota cadence ("3 times a week, any day").

    A quota names no day, so there is no task row and no ``first_occurrence_date``
    to invent. This additive payload carries the anchor's identity plus the
    current period and target; the first row appears only when the user logs one.
    """

    series_id: str
    repeat: RepeatRule
    repeat_label: str
    period_start: date
    period_end: date
    target_count: int


#: ``POST /api/tasks`` returns today's ordinary task, the series-created payload
#: when the first rule date is in the future, or the quota payload when the rule
#: is a quota. One-off creates always return the plain ``TaskResponse``, so
#: existing clients are untouched.
TaskCreateResponse = TaskResponse | TaskSeriesCreatedResponse | TaskQuotaCreatedResponse


class SeriesUpdateRequest(BaseModel):
    """The body of the series-addressed edit/stop.

    ``repeat`` is the field whose presence matters: omitted is a 400, a rule
    changes the cadence/target/rule, and ``null`` is the stop signal. A quota has
    no occurrence row to address, so this is the only user-reachable way to
    change its target or flip its cadence.
    """

    repeat: RepeatRuleInput | None = None


class SeriesResponse(BaseModel):
    """The series-addressed read echo after an edit or stop."""

    series_id: str
    repeat: RepeatRule | None
    repeat_label: str | None
    period_start: date | None = None
    period_end: date | None = None
    target_count: int | None = None


class LogQuotaRequest(BaseModel):
    """A quota log: the local day the act happened (default: the user's today).

    ``count`` records how many completions this log stands for. Two sessions in
    one day are still one per-day row; the count is what the reads sum.
    """

    day: date | None = Field(default=None, alias="date")
    count: int = Field(default=1, ge=1, description="Completions this log records.")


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
    #: The task's own status ("in_progress" reads "Started"; "skipped" stays on
    #: screen 1 for the day it was skipped).
    status: str
    reference: str
    title: str
    zone: BoardZone
    #: When the task landed; with ``board_rank`` it is the order key a client
    #: needs to merge today's crossed-off rows back in place (#573).
    created_at: datetime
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
    #: The read-only series identity the row was materialized from, or None for
    #: a one-off card. The board derives the occurrence's day token from it, so a
    #: row whose repeat was removed still names its day.
    series_id: str | None = None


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


class QuotaCard(BaseModel):
    """A quota's derived period card ("Work out · 0 of 3 this week · 3 left").

    Never a Task row: the card is derived from the anchor + its completions, so
    it can appear on the board while the target is unmet and vanish when it is
    met without a synthetic task or a second lifecycle.
    """

    series_id: str
    title: str
    goal_id: str | None = None
    period: str
    period_start: date
    period_end: date
    target_count: int
    done_count: int
    remaining: int
    met: bool
    cadence_label: str
    progress_label: str

    @classmethod
    def from_status(cls, status: "QuotaStatus") -> "QuotaCard":
        """The one mapping from the domain's derived status to its wire card."""
        return cls(**status.as_card())


class BoardEvidence(BaseModel):
    """A recurring series' quiet Missed/owed evidence on the day surface.

    Derived from the occurrence rows (the system close's provenance plus the
    still-open past days), never a new status, row or score. ``owed`` is the day
    still unmarked inside the grace window; ``missed`` is the day the system has
    already closed quietly.
    """

    series_id: str
    title: str
    missed: int = 0
    owed: int = 0
    last_missed_on: date | None = None


class WhiteboardRead(BaseModel):
    """The four zones, counts, carried markers and the drawer's order."""

    date: date
    order_mode: OrderMode
    zones: BoardZones
    counts: BoardCounts
    coach_order: list[CoachOrderEntry] | None = None
    #: Active quota series whose target is not yet met for the current period.
    #: Derived, never a row: the board renders one card with the log gesture.
    quotas: list[QuotaCard] = Field(default_factory=list)
    #: Recent Missed/owed evidence for recurring series, so a closed day does not
    #: vanish without a trace (additive; the board renders one quiet line each).
    evidence: list[BoardEvidence] = Field(default_factory=list)


class InsightResponse(BaseModel):
    type: str
    severity: str
    message: str
    detail: str | None = None
    task_id: str | None = None
    date: str | None = None
