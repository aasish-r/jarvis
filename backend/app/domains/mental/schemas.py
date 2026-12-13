from datetime import date as Date
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class FocusDashboardStats(BaseModel):
    planned_focus_minutes: int
    actual_focus_minutes: int
    distraction_opens: int
    slipped_minutes: int


class FocusDashboardBlock(BaseModel):
    id: str
    start_time: str
    end_time: str
    title: str
    planned_minutes: int
    focused_minutes: int
    slipped_minutes: int
    opens: int
    top_distraction: str | None = None


class FocusDashboardDistraction(BaseModel):
    label: str
    opens: int
    active_minutes: int
    context: str


class FocusDashboardResponse(BaseModel):
    date: Date
    stats: FocusDashboardStats
    blocks: list[FocusDashboardBlock]
    top_distractions: list[FocusDashboardDistraction]


class FocusOverviewBlock(BaseModel):
    status: Literal["clean", "distracted"]
    distraction_minutes: int


class FocusSummary(BaseModel):
    required_focus_minutes: int | None = None
    today_focus_minutes: int
    in_block_distraction_minutes: int
    blocks: list[FocusOverviewBlock]


class FocusRuleEvidence(BaseModel):
    id: str
    text: str
    status: Literal["on_track", "behind", "awaiting_evidence"]
    detail: str


class FocusTrendDay(BaseModel):
    day: str
    focus_quality: float | None = None
    work_quality: float | None = None
    planned_min: int = 0
    focused_min: int = 0
    opens: int = 0
    below_baseline: bool = False
    required_focus_minutes: int | None = None
    in_block_distraction_minutes: int = 0
    day_distraction_minutes: int = 0


class FocusFollowThrough(BaseModel):
    done: int
    dropped: int
    rate: float


class FocusRupture(BaseModel):
    label: str
    opens: int


class FocusPlanVsReality(BaseModel):
    planned_min: int
    focused_min: int
    note: str | None = None


class FocusTrend(BaseModel):
    days: list[FocusTrendDay]
    follow_through: FocusFollowThrough
    top_ruptures: list[FocusRupture]
    plan_vs_reality: FocusPlanVsReality
    has_history: bool = False


class FocusOverviewResponse(BaseModel):
    date: Date
    focus_summary: FocusSummary
    day_distractions: dict[str, Any]
    rules: list[FocusRuleEvidence]
    progress: dict[str, Any]


# --- Focus week (#557) --------------------------------------------------------
#
# ``GET /api/mental/focus-week`` is everything the Focus page draws for one week
# or month. Vocabulary: **distraction** is tracked-app use *during a focus block*
# (its planned window or an in-progress focus session) and nothing else. Tracked
# use outside every focus block is "where your time went": neutral minutes and
# opens, never called distraction. Every "previous" value is the previous period
# over the same days (Mon–Thu vs Mon–Thu while a week is still running).

FocusPeriod = Literal["week", "month"]


class FocusFigure(BaseModel):
    """One headline number with its change against the previous period."""

    #: This period's value (minutes, days, opens or a rating, per figure). ``None``
    #: when there is nothing to measure (no check-ins for the average rating).
    value: float | None = None
    #: The same measure over the previous period's same days.
    previous: float | None = None
    #: ``value - previous``; ``None`` when either side is ``None``.
    change: float | None = None


class FocusFollowThroughFigure(BaseModel):
    """Follow-through as counts of focus blocks, never a rate or "missed"."""

    done: int = 0
    dropped: int = 0
    previous_done: int = 0
    previous_dropped: int = 0


class FocusFigures(BaseModel):
    """The five figures at the top of the page (AC3)."""

    #: Focused minutes over the period (planned minus in-block distraction).
    focused_minutes: FocusFigure
    #: The daily focus target in minutes from the owner's Memory rule, if any.
    target_minutes: int | None = None
    #: Days in the period (so far) whose focused minutes reached the target.
    target_days_hit: FocusFigure
    #: Days in the period (so far) that had a target, the denominator of the above.
    target_days: int = 0
    #: Opens of tracked apps and sites during focus blocks.
    in_focus_opens: FocusFigure
    follow_through: FocusFollowThroughFigure
    #: Average check-in focus rating (session feedback, 1–5) over the period.
    avg_focus_rating: FocusFigure


class FocusWeekDay(BaseModel):
    """One day column, shared by every chart on the page (AC5, AC6)."""

    day: Date
    #: Minutes focused that day (planned focus minus in-block distraction).
    focused_min: int = 0
    planned_min: int = 0
    #: That day's target from the Memory rule (the dashed line); ``None`` if no rule.
    target_min: int | None = None
    #: Tracked-app opens and minutes during focus blocks: the distraction charts.
    in_focus_opens: int = 0
    in_focus_minutes: int = 0
    #: Tracked-app minutes and opens outside every focus block: neutral, never distraction.
    outside_minutes: int = 0
    outside_opens: int = 0
    #: True for days after today inside the period (drawn empty, not as zero).
    future: bool = False


class FocusAppRow(BaseModel):
    """One app or site in a per-app table, canonical label (YouTube web + app = YouTube)."""

    label: str
    opens: int = 0
    minutes: int = 0
    previous_opens: int = 0
    previous_minutes: int = 0


class FocusOutsideTotals(BaseModel):
    """'Where your time went' totals for the period: outside focus, neutral."""

    minutes: int = 0
    opens: int = 0
    previous_minutes: int = 0
    previous_opens: int = 0


class FocusCheckIn(BaseModel):
    """The block's check-in (session feedback), when the owner gave one."""

    focus_rating: int | None = None
    work_rating: int | None = None
    note: str | None = None


class FocusTodayBlock(BaseModel):
    """One focus block row under Today (AC16)."""

    id: str
    #: Local clock times, ``HH:MM``.
    start_time: str
    end_time: str
    title: str
    #: The block's planner status; ``cancelled`` is drawn dashed as dropped.
    status: Literal["planned", "in_progress", "done", "cancelled"]
    planned_minutes: int = 0
    focused_minutes: int = 0
    #: Tracked-app opens during the block.
    opens: int = 0
    #: The app or site with the most in-block minutes; ``None`` for a clean block.
    breaker_app: str | None = None
    #: Minutes from the block's start to the first in-block open; ``None`` if clean.
    first_slip_minute: int | None = None
    check_in: FocusCheckIn | None = None


class FocusRibbonMark(BaseModel):
    """A tracked-app open on the 07–23 ribbon."""

    #: Local minute of the day (0–1439) the open started.
    minute: int = Field(ge=0, le=1439)
    label: str
    minutes: int = 0
    #: True inside a focus block (a distraction mark); false is a neutral outside mark.
    in_focus: bool


class FocusToday(BaseModel):
    """One day's blocks and marks: the Day view's timeline."""

    date: Date
    #: The ribbon's local hour range.
    ribbon_start_hour: int = 7
    ribbon_end_hour: int = 23
    blocks: list[FocusTodayBlock] = Field(default_factory=list)
    marks: list[FocusRibbonMark] = Field(default_factory=list)


class FocusTargetOffer(BaseModel):
    """A 15-minute raise or step-down the owner may accept (AC14). Never auto-applied."""

    direction: Literal["raise", "step_down"]
    from_minutes: int
    to_minutes: int
    #: Weekdays in the last five that hit (raise) or missed (step down) the target.
    count: int
    of_days: int = 5
    #: One plain line, e.g. "You hit 2h on 4 of the last 5 weekdays."
    statement: str


class FocusTarget(BaseModel):
    """The Target strip: the Memory rule behind the target and any offer."""

    rule_id: str | None = None
    rule_text: str | None = None
    minutes: int | None = None
    offer: FocusTargetOffer | None = None


class FocusLesson(BaseModel):
    """A Memory lesson about focus, listed under "What works for you" (AC17)."""

    id: str
    text: str
    #: The quote it was saved with, when there is one.
    quote: str | None = None
    saved_at: datetime
    #: Where it was saved, in words ("Weekly review", "Focus check-in", "Assistant").
    saved_from: str | None = None


ThemeIdeaAction = Literal["make_change", "ask_jarvis", "mark_as_work"]


class FocusThemeIdea(BaseModel):
    """The one idea attached to a top theme, with the action it offers (AC12)."""

    text: str
    action: ThemeIdeaAction
    #: For ``mark_as_work``: the tracked item to set to category ``professional``.
    tracked_item_id: str | None = None


class FocusTheme(BaseModel):
    """One "why" theme: pause answers grouped under a label in the owner's words."""

    label: str
    count: int
    #: One answer from this theme, verbatim.
    example_quote: str
    #: Optional coaching reason value the theme matches (``unclear``, ``too-hard`` …).
    reason: str | None = None
    idea: FocusThemeIdea | None = None


class FocusPauseCounts(BaseModel):
    """How pauses in the period ended (AC11)."""

    total: int = 0
    back: int = 0
    skip: int = 0
    answered: int = 0


class FocusWhy(BaseModel):
    """ "Why you opened them during focus" (AC12). Themes are empty below ``min_answers``."""

    answer_count: int = 0
    min_answers: int = 10
    themes: list[FocusTheme] = Field(default_factory=list)
    pauses: FocusPauseCounts = Field(default_factory=FocusPauseCounts)


class FocusWeekResponse(BaseModel):
    """Everything the Focus page draws for one period (``GET /api/mental/focus-week``)."""

    period: FocusPeriod
    #: The period's first and last local day (Monday–Sunday, or the calendar month).
    start: Date
    end: Date
    #: The previous period's first and last local day, for the arrows and the deltas.
    previous_start: Date
    previous_end: Date
    #: The owner's local today.
    today: Date
    figures: FocusFigures
    days: list[FocusWeekDay]
    #: Per-app tables: during focus (distraction) and outside focus (neutral).
    in_focus_apps: list[FocusAppRow] = Field(default_factory=list)
    outside_apps: list[FocusAppRow] = Field(default_factory=list)
    outside_totals: FocusOutsideTotals = Field(default_factory=FocusOutsideTotals)
    target: FocusTarget = Field(default_factory=FocusTarget)
    lessons: list[FocusLesson] = Field(default_factory=list)
    why: FocusWhy = Field(default_factory=FocusWhy)


class FocusDayPause(BaseModel):
    """One pause during focus on the chosen day, with the owner's answer."""

    id: str
    #: Local clock time the pause was shown, ``HH:MM``.
    time: str
    #: The app or site that opened (canonical label, "YouTube").
    label: str
    outcome: Literal["back", "skip", "answered"]
    #: The owner's own words when they answered; ``None`` otherwise.
    answer: str | None = None


class FocusDayResponse(BaseModel):
    """One day of focus (``GET /api/mental/focus-day?date=``): the Day view.

    Built from the same facts as the week read, so it works for any day, not
    just today. A running block appears in ``detail.blocks`` with status
    ``in_progress``; it carries no action (Finish is the top bar's).
    """

    date: Date
    #: The owner's local today.
    today: Date
    #: Focused minutes (planned minus in-block distraction) and the planned total.
    focused_minutes: int = 0
    planned_minutes: int = 0
    #: The day's target from the Memory rule; ``None`` when there is no rule.
    target_minutes: int | None = None
    #: Focus blocks that count (begun, not dropped).
    block_count: int = 0
    #: Tracked-app opens during focus blocks.
    in_focus_opens: int = 0
    #: Neutral tracked-app minutes outside every block.
    outside_minutes: int = 0
    detail: FocusToday
    pauses: list[FocusDayPause] = Field(default_factory=list)
    pause_counts: FocusPauseCounts = Field(default_factory=FocusPauseCounts)


class FocusTargetAcceptRequest(BaseModel):
    """Accept the offered target change; the server re-checks it against the offer."""

    direction: Literal["raise", "step_down"]
    to_minutes: int = Field(gt=0, le=24 * 60)


class FocusTargetAcceptResponse(BaseModel):
    """The edited Memory rule."""

    rule_id: str
    rule_text: str
    minutes: int


# --- The pause (#557, device-token plane) ------------------------------------


class PauseWindow(BaseModel):
    """A focus window a device can pause in: a planned focus block or a focus session."""

    #: The planner block; a focus session is an ``in_progress`` block too.
    time_block_id: str
    title: str
    #: UTC instants.
    starts_at: datetime
    ends_at: datetime
    source: Literal["planned", "session"]


class PauseTrackedItem(BaseModel):
    """A tracked app or site and whether it pauses during focus (AC19)."""

    id: str
    kind: Literal["web", "android"]
    domain: str | None = None
    app_package: str | None = None
    #: Display name (canonical label).
    label: str
    #: True only when ``pause_enabled`` and the category is not ``professional``.
    pauses: bool


class PauseContextResponse(BaseModel):
    """``GET /api/mental/pause/context``: what a device needs to decide offline (AC7–AC9)."""

    #: Server time (UTC) the context was computed at.
    now: datetime
    #: The focus window running now, or ``None`` (then the device shows nothing).
    running: PauseWindow | None = None
    #: Minutes left in the running window.
    minutes_left: int | None = None
    #: Today's focus windows that have not ended yet (including the running one).
    windows: list[PauseWindow] = Field(default_factory=list)
    #: This week's change (the Weekly review behaviour), one line, or ``None``.
    change: str | None = None
    #: Up to 3 one-tap shortcuts: the owner's most-used recent theme labels.
    shortcuts: list[str] = Field(default_factory=list, max_length=3)
    tracked: list[PauseTrackedItem] = Field(default_factory=list)
    #: How long the app or site opens after a pause without pausing again.
    open_minutes: int = 5


class PauseRequest(BaseModel):
    """``POST /api/mental/pause``: what the owner chose at a pause."""

    outcome: Literal["back", "skip", "answered"]
    platform: Literal["web", "android"]
    domain: str | None = Field(default=None, max_length=255)
    app_package: str | None = Field(default=None, max_length=255)
    #: The window the device believed was running; the server re-resolves it.
    time_block_id: str | None = None
    #: When the pause was shown (defaults to the server's now).
    occurred_at: datetime | None = None
    #: Free-text answer to "What pulled you here?" (``answered`` only).
    answer: str | None = Field(default=None, max_length=500)
    #: A tapped shortcut's theme label (``answered`` only; joins it with no model call).
    shortcut: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _check(self) -> "PauseRequest":
        if (self.domain is None) == (self.app_package is None):
            raise ValueError("Provide exactly one of 'domain' or 'app_package'")
        if self.platform == "web" and self.domain is None:
            raise ValueError("A web pause names its site in 'domain'")
        if self.platform == "android" and self.app_package is None:
            raise ValueError("An android pause names its app in 'app_package'")
        has_answer = bool((self.answer or "").strip()) or bool((self.shortcut or "").strip())
        if self.outcome == "answered" and not has_answer:
            raise ValueError("An answered pause needs an 'answer' or a 'shortcut'")
        if self.outcome != "answered" and has_answer:
            raise ValueError("Only an answered pause carries an answer or shortcut")
        return self


class PauseAction(BaseModel):
    """An action the reply offers on an existing object."""

    kind: Literal["split_task"]
    task_id: str
    task_title: str


class PauseReply(BaseModel):
    """Jarvis's one specific next step, shown on the pause (AC10)."""

    #: A short headline line, e.g. "Write the three headings you already know".
    headline: str
    #: One sentence, never shaming.
    body: str
    action: PauseAction | None = None


class PauseResponse(BaseModel):
    """The recorded pause and what the device shows next."""

    id: str
    outcome: Literal["back", "skip", "answered"]
    #: ``None`` for back / skip, or when the model failed or was slow.
    reply: PauseReply | None = None
    #: The theme the answer joined, in the owner's words.
    theme: str | None = None
    open_minutes: int = 5
