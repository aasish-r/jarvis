"""The coaching HTTP surface shared by the web and the phone (#182/#186/#191).

These routes are deliberately outside ``app.domains.coaching``: they compose the
coaching domain with the bell (skip a check-back) and settings (read-only
preferences), and a domain may not import the domains that import it. A surface
module may import all of them without creating a cycle.

Every route accepts the paired device token through the ADR-0029 dependency, so
the Android client uses the same contract as the web. The server owns every
number: the client never computes a count, a free window or a comparison.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from datetime import date as DateType
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as user_today
from app.domains.coaching import focus as focus_service
from app.domains.coaching.board import (
    BOARD_OBSERVE_TRIGGERS,
    dismiss_board_signal,
    observe_board,
)
from app.domains.coaching.board_rank import rank_board_backlog
from app.domains.coaching.day_items import (
    DayItem,
    PlanVsActual,
    list_day_items,
    plan_vs_actual,
    unresolved_day_items,
)
from app.domains.coaching.day_line import day_line
from app.domains.coaching.digest import coach_digest, pending_digest
from app.domains.coaching.focus_models import (
    FocusChangeOut,
    FocusNextAcceptIn,
    FocusNextAcceptOut,
    FocusNextOut,
    LessonOfferOut,
    PatternSource,
)
from app.domains.coaching.methods import COACH_METHODS, method_is_enabled
from app.domains.coaching.reasons import REASON_QUESTIONS, Reason
from app.domains.coaching.resolve import resolve_item
from app.domains.coaching.review import WeeklyReviewDraft
from app.domains.coaching.review import answer_step as answer_review_step
from app.domains.coaching.review import current_review as current_weekly_review
from app.domains.coaching.review import read_review as read_weekly_review
from app.domains.mental.schemas import FocusPeriod
from app.domains.settings.service import (
    get_coach_methods,
    get_coach_sources,
    get_push_level,
)
from app.domains.suggestions import check_backs as check_back_service
from app.domains.suggestions.coaching import COACHING_CHECK_BACK, is_expired
from app.domains.suggestions.service import get_suggestion

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/coaching", tags=["coaching"])


# --- schemas -----------------------------------------------------------------


class BoardObservationOut(BaseModel):
    signal_id: str
    statement: str
    question: str
    sample_size: int
    provenance: str
    #: The card the note is about, so the margin never repeats it as a card.
    subject_task_id: str | None = None


class BoardSuggestionOut(BaseModel):
    id: str
    title: str
    reason: str
    kind: Literal["carried", "due_today", "quick_win", "due_this_week", "stale"]
    #: The margin heading: where accepting the suggestion puts the card.
    section: Literal["today", "this_week", "worth_a_look"]
    task_title: str
    task_id: str
    #: The day an ``Add to this week`` accept schedules; null otherwise.
    on_date: DateType | None = None


class BoardObserveIn(BaseModel):
    # ``DateType`` avoids the field name shadowing the imported ``date`` class
    # while the annotation is resolved.
    date: DateType | None = None
    trigger: Literal[
        "opened",
        "card_added",
        "first_cross_off",
        "stale_pulled",
        "overcommitted",
        "board_changed",
    ] = "opened"


class BoardObserveOut(BaseModel):
    observation: BoardObservationOut | None = None
    ambient_line: str | None = None
    suggestions: list[BoardSuggestionOut] = Field(default_factory=list)
    more: bool = False


class BoardDismissIn(BaseModel):
    signal_id: str


class BoardDismissOut(BaseModel):
    ok: bool = True


class BoardRankIn(BaseModel):
    date: DateType | None = None


class BoardRankEntryOut(BaseModel):
    task_id: str
    reason: str


class BoardRankOut(BaseModel):
    date: date
    source: Literal["model", "fallback"]
    ranking: list[BoardRankEntryOut]
    generated_at: datetime


class DayItemOut(BaseModel):
    """One day item with its own outcome and reason (ADR-0035: no disposition row)."""

    ref_type: str
    ref_id: str
    title: str
    status: str
    minutes: int | None = None
    reason: str | None = None


class PlanVsActualOut(BaseModel):
    date: date
    planned_minutes: int
    away_minutes: int
    label: str
    planned_items: int
    done_items: int
    unresolved_items: int


class DayReviewOut(BaseModel):
    date: date
    items: list[DayItemOut]
    unresolved_count: int
    plan_vs_actual: PlanVsActualOut


class ResolveIn(BaseModel):
    """Resolve one day item: done, or dropped with an optional reason.

    There is no note and no destination — the reason is the item's own record and
    a move is an ordinary plan edit (ADR-0035). ``ref_type`` may be omitted when
    the item's own type is enough to tell.
    """

    ref_type: Literal["time_block", "task"] | None = None
    ref_id: str
    outcome: Literal["done", "dropped"]
    # Optional for both outcomes; when given it must be one of the eight.
    reason: str | None = None
    day: date | None = None


class ResolveResultOut(BaseModel):
    item: DayItemOut
    next_step: str
    day_line: str | None = None


class SkipOut(BaseModel):
    skipped: bool
    suppressed_until: str


class DigestItemOut(BaseModel):
    id: str
    kind: str
    statement: str
    question: str
    status: str
    carried_from: date | None = None
    answer_reason: str | None = None


class DigestOut(BaseModel):
    date: date
    items: list[DigestItemOut]
    cap: int


class DayLineSegmentOut(BaseModel):
    """One labelled fragment of the line; ``kind`` is its meaning."""

    kind: str
    text: str


class DayLineOut(BaseModel):
    date: date
    as_of: str
    line: str | None
    segments: list[DayLineSegmentOut] = []
    zero: bool


class DeviceTodayOut(BaseModel):
    date: date
    as_of: str
    day_line: DayLineOut
    items: list[DayItemOut]
    digest: DigestOut


class CoachPreferencesOut(BaseModel):
    families: dict[str, bool]
    push_level: int
    methods: list[dict[str, object]]


class WeeklyReviewNumbersOut(BaseModel):
    planned: int
    done: int
    dropped: int
    open: int


class WeeklyReviewPatternOut(BaseModel):
    statement: str
    sample_size: int
    #: The pattern's kind and measure (#557); ``None`` for patterns that predate it.
    source: PatternSource | None = None


class WeeklyReviewBehaviourOut(BaseModel):
    text: str
    anchor: str
    bad_day_minimum: str
    if_then: str
    series_id: str | None


class WeeklyReviewDraftOut(BaseModel):
    """Exactly ``WeeklyReviewDraft`` in ``frontend/src/types/coaching.ts``.

    ``step`` 1-4 is the step to answer, 5 means complete. ``numbers`` is a set
    of counts and is never rendered as a score.
    """

    id: str | None
    week_start: date
    week_end: date
    step: int
    numbers: WeeklyReviewNumbersOut | None = None
    pattern: WeeklyReviewPatternOut | None = None
    #: The owner's own answer to step 3; null until they give it.
    change: str | None = None
    behaviour: WeeklyReviewBehaviourOut | None = None
    as_of: str
    #: A focus pattern's proposed change, offered at step 3 until it is answered.
    #: A suggestion, never the chosen change (#557). Left off the wire when there is
    #: none (optional in the TS type).
    suggested_change: str | None = Field(default=None, exclude_if=lambda v: v is None)
    #: Set when the review closes a week whose change held: "Keep it as a lesson".
    #: Left off the wire when there is no offer (optional in the TS type).
    lesson_offer: LessonOfferOut | None = Field(default=None, exclude_if=lambda v: v is None)


class StartWeeklyReviewIn(BaseModel):
    week_start: date | None = None


class AnswerWeeklyReviewIn(BaseModel):
    week_start: date
    step: int
    answer: dict[str, object] = Field(default_factory=dict)


def _weekly_review_out(draft: WeeklyReviewDraft) -> WeeklyReviewDraftOut:
    return WeeklyReviewDraftOut(
        id=draft.id,
        week_start=draft.week_start,
        week_end=draft.week_end,
        step=draft.step,
        numbers=(
            WeeklyReviewNumbersOut(
                planned=draft.numbers.planned,
                done=draft.numbers.done,
                dropped=draft.numbers.dropped,
                open=draft.numbers.open,
            )
            if draft.numbers is not None
            else None
        ),
        pattern=(
            WeeklyReviewPatternOut(
                statement=draft.pattern.statement,
                sample_size=draft.pattern.sample_size,
                source=_pattern_source(getattr(draft.pattern, "source", None)),
            )
            if draft.pattern is not None
            else None
        ),
        change=draft.change,
        suggested_change=draft.suggested_change,
        behaviour=(
            WeeklyReviewBehaviourOut(
                text=draft.behaviour.text,
                anchor=draft.behaviour.anchor,
                bad_day_minimum=draft.behaviour.bad_day_minimum,
                if_then=draft.behaviour.if_then,
                series_id=draft.behaviour.series_id,
            )
            if draft.behaviour is not None
            else None
        ),
        as_of=draft.as_of.isoformat(),
        lesson_offer=_lesson_offer(getattr(draft, "lesson_offer", None)),
    )


def _pattern_source(value: object) -> PatternSource | None:
    """A draft pattern's source, whichever form the domain holds it in."""
    if value is None:
        return None
    return PatternSource.model_validate(value, from_attributes=True)


def _lesson_offer(value: object) -> LessonOfferOut | None:
    if value is None:
        return None
    return LessonOfferOut.model_validate(value, from_attributes=True)


NEXT_STEP: dict[str, str] = {
    "done": "That counts.",
    "dropped": "Dropped cleanly. Name what replaces it if something does.",
}


# --- mappers -----------------------------------------------------------------


def _item_out(item: DayItem) -> DayItemOut:
    return DayItemOut(
        ref_type=item.ref_type,
        ref_id=item.ref_id,
        title=item.title,
        status=item.status,
        minutes=item.minutes,
        reason=item.reason,
    )


def _next_step(outcome: str, reason: str | None) -> str:
    """The intervention line: the reason's own question when one was recorded."""
    if reason:
        try:
            return REASON_QUESTIONS[Reason(reason)]
        except ValueError:
            pass
    return NEXT_STEP.get(outcome, "Noted.")


def _plan_out(plan: PlanVsActual) -> PlanVsActualOut:
    return PlanVsActualOut(
        date=plan.day,
        planned_minutes=plan.planned_minutes,
        away_minutes=plan.away_minutes,
        label=plan.away_of_planned_label,
        planned_items=plan.planned_items,
        done_items=plan.done_items,
        unresolved_items=plan.unresolved_items,
    )


async def _day_line_out(db: AsyncSession, user_id: str, on: date) -> DayLineOut:
    """The one snapshot both clients read; the server's own segments travel with it.

    The line is composed once in the coaching domain, so this never re-splits the
    sentence to recover its meaning.
    """
    line = await day_line(db, user_id, today=on)
    return DayLineOut(
        date=on,
        as_of=datetime.now(UTC).isoformat(),
        line=line.text if line is not None else None,
        segments=[
            DayLineSegmentOut(kind=segment.kind, text=segment.text)
            for segment in (line.segments if line is not None else ())
        ],
        zero=line is None,
    )


async def _resolve_date(db: AsyncSession, user_id: str, value: date | None) -> date:
    return value if value is not None else await user_today(db, user_id)


# --- routes ------------------------------------------------------------------


@router.get("/day-line", response_model=DayLineOut)
async def get_day_line_route(
    date_: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> DayLineOut:
    """The day's quiet line, or the zero snapshot when there is nothing true to say.

    ``date`` defaults to the user's local today; the Journal passes the day it is
    showing. The phone's device token is accepted like every other route here.
    """
    on = await _resolve_date(db, current_user.id, date_)
    return await _day_line_out(db, current_user.id, on)


@router.get("/day", response_model=DayReviewOut)
async def get_day_route(
    date_: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> DayReviewOut:
    """All the day's items (including drops) with the honest plan-vs-actual."""
    on = await _resolve_date(db, current_user.id, date_)
    items = await list_day_items(db, current_user.id, on)
    unresolved = await unresolved_day_items(db, current_user.id, on)
    plan = await plan_vs_actual(db, current_user.id, on)
    return DayReviewOut(
        date=on,
        items=[_item_out(item) for item in items],
        unresolved_count=len(unresolved),
        plan_vs_actual=_plan_out(plan),
    )


@router.get("/plan-vs-actual", response_model=PlanVsActualOut)
async def get_plan_vs_actual_route(
    date_: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> PlanVsActualOut:
    on = await _resolve_date(db, current_user.id, date_)
    return _plan_out(await plan_vs_actual(db, current_user.id, on))


@router.post("/resolve", response_model=ResolveResultOut)
async def resolve_item_route(
    payload: ResolveIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> ResolveResultOut:
    """Resolve one item: ``done`` completes it, ``dropped`` cancels/skips it.

    The reason is optional for both outcomes; when supplied it must be one of the
    eight, otherwise the response is a 400. The write goes through the owning
    planner/tasks service, so no resolution record is stored (ADR-0035). The
    returned item carries the item's final ``status`` and ``reason``.
    """
    try:
        resolved = await resolve_item(
            db,
            current_user.id,
            ref_type=payload.ref_type,
            ref_id=payload.ref_id,
            outcome=payload.outcome,
            reason=payload.reason,
            day=payload.day,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    on = payload.day if payload.day is not None else resolved.day
    line = await day_line(db, current_user.id, today=on)
    return ResolveResultOut(
        item=_item_out(resolved.item),
        next_step=_next_step(payload.outcome, resolved.item.reason),
        day_line=line.text if line is not None else None,
    )


@router.post("/check-backs/{suggestion_id}/skip", response_model=SkipOut)
async def skip_check_back_route(
    suggestion_id: str,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> SkipOut:
    """Defer a check-back one day without resolving or ignoring the task."""
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if suggestion is None:
        raise HTTPException(status_code=404, detail="Check-back not found")
    if suggestion.type != COACHING_CHECK_BACK:
        raise HTTPException(status_code=409, detail="That suggestion is not a check-back.")
    if suggestion.status != "pending":
        raise HTTPException(status_code=409, detail=f"Check-back is already {suggestion.status}.")
    on = await user_today(db, current_user.id)
    if is_expired(suggestion, on):
        raise HTTPException(status_code=409, detail="That check-back has expired.")
    try:
        until = await check_back_service.skip_check_back(db, current_user.id, suggestion, today=on)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return SkipOut(skipped=True, suppressed_until=until)


@router.get("/device/today", response_model=DeviceTodayOut)
async def get_device_today_route(
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> DeviceTodayOut:
    """The phone's one coaching read: day line, decision items and the digest."""
    on = await user_today(db, current_user.id)
    line = await _day_line_out(db, current_user.id, on)
    items = await unresolved_day_items(db, current_user.id, on)
    digest = coach_digest(await pending_digest(db, current_user.id, today=on))
    await db.commit()
    return DeviceTodayOut(
        date=on,
        as_of=line.as_of,
        day_line=line,
        items=[_item_out(item) for item in items],
        digest=DigestOut(
            date=on,
            items=[
                DigestItemOut(
                    id=item.id,
                    kind=item.kind,
                    statement=item.statement,
                    question=item.question,
                    status=item.status,
                    carried_from=item.carried_from,
                    answer_reason=item.answer_reason,
                )
                for item in digest
            ],
            cap=3,
        ),
    )


@router.get("/device/preferences", response_model=CoachPreferencesOut)
async def get_device_preferences_route(
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> CoachPreferencesOut:
    """Read-only coaching preferences. Consent is edited on the web only."""
    families = await get_coach_sources(db, current_user.id)
    push_level = await get_push_level(db, current_user.id)
    methods = await get_coach_methods(db, current_user.id)
    return CoachPreferencesOut(
        families=families,
        push_level=push_level,
        methods=[
            {
                "key": method.key,
                "name": method.name,
                "enabled": method_is_enabled(methods, method.key),
            }
            for method in COACH_METHODS
        ],
    )


@router.get("/review/current", response_model=WeeklyReviewDraftOut)
async def get_current_review_route(
    week_start: date | None = Query(default=None),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> WeeklyReviewDraftOut:
    """The weekly review draft, if one exists. A read never creates one.

    The review starts at the weekly moment (``POST /review/start``) or on an
    answered step; asking for the current draft must not conjure a review the
    user never opened, or the card would be permanent noise on the journal.
    404 when there is no draft for the default (or explicit) week.
    """
    draft = await read_weekly_review(db, current_user.id, week_start=week_start)
    if draft is None:
        raise HTTPException(status_code=404, detail="No weekly review yet.")
    return _weekly_review_out(draft)


@router.post("/review/start", response_model=WeeklyReviewDraftOut)
async def start_review_route(
    payload: StartWeeklyReviewIn | None = None,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> WeeklyReviewDraftOut:
    """The on-demand trigger: start (or resume) this week's review."""
    week_start = payload.week_start if payload is not None else None
    draft = await current_weekly_review(db, current_user.id, week_start=week_start)
    await db.commit()
    return _weekly_review_out(draft)


@router.post("/review/answer", response_model=WeeklyReviewDraftOut)
async def answer_review_route(
    payload: AnswerWeeklyReviewIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> WeeklyReviewDraftOut:
    """Persist one answered step. Skipping ahead is a 400, never a silent jump."""
    try:
        draft = await answer_review_step(
            db,
            current_user.id,
            payload.week_start,
            payload.step,
            payload.answer,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return _weekly_review_out(draft)


class KeepLessonIn(BaseModel):
    week_start: date


class KeptLessonOut(BaseModel):
    id: str
    text: str


@router.post("/review/lesson", response_model=KeptLessonOut)
async def keep_review_lesson_route(
    payload: KeepLessonIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> KeptLessonOut:
    """Keep it as a lesson: save the review's lesson offer, tied to the review (AC17)."""
    try:
        memory = await focus_service.keep_lesson(
            db, current_user.id, payload.week_start, await user_today(db, current_user.id)
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return KeptLessonOut(id=memory.id, text=memory.text)


# --- board coach surface (#222) ----------------------------------------------


@router.post("/board/observe", response_model=BoardObserveOut)
async def observe_board_route(
    payload: BoardObserveIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> BoardObserveOut:
    """One deterministic coach read for the whiteboard.

    The only write is the coaching signal state for the raised observation; the
    response carries at most one observation, one ambient line and up to two
    suggestions per section. Gating (the ``BOARD`` push level) is decided here on
    the server; the client invents no copy. The suggestions are grouped by
    destination: add to today, add to this week, and the Discuss-only worth-a-look
    cards.
    """
    if payload.trigger not in BOARD_OBSERVE_TRIGGERS:
        raise HTTPException(status_code=422, detail="Unknown board trigger")
    on = await _resolve_date(db, current_user.id, payload.date)
    read = await observe_board(db, current_user.id, day=on, trigger=payload.trigger)
    await db.commit()
    observation = (
        BoardObservationOut(
            signal_id=read.observation.signal_id,
            statement=read.observation.statement,
            question=read.observation.question,
            sample_size=read.observation.sample_size,
            provenance=read.observation.provenance,
            subject_task_id=read.observation.subject_task_id,
        )
        if read.observation is not None
        else None
    )
    return BoardObserveOut(
        observation=observation,
        ambient_line=read.ambient_line,
        suggestions=[
            BoardSuggestionOut(
                id=suggestion.id,
                title=suggestion.title,
                reason=suggestion.reason,
                kind=suggestion.kind,
                section=suggestion.section,
                task_title=suggestion.task_title,
                task_id=suggestion.task_id,
                on_date=suggestion.on_date,
            )
            for suggestion in read.suggestions
        ],
        more=read.more,
    )


@router.post("/board/dismiss", response_model=BoardDismissOut)
async def dismiss_board_route(
    payload: BoardDismissIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> BoardDismissOut:
    """Dismiss one raised observation; two consecutive ignores suppress it."""
    try:
        await dismiss_board_signal(db, current_user.id, payload.signal_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await db.commit()
    return BoardDismissOut()


@router.post("/board/rank", response_model=BoardRankOut)
async def rank_board_route(
    payload: BoardRankIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> BoardRankOut:
    """The model-ranked Coach order for the SOMEDAY drawer (#6).

    Read-only: one LLM call over the user's grounded SOMEDAY facts when it
    validates; otherwise the deterministic whiteboard order with ``source:
    "fallback"``. No task, signal, bell or conversation write.
    """
    on = await _resolve_date(db, current_user.id, payload.date)
    result = await rank_board_backlog(db, current_user.id, day=on)
    return BoardRankOut(
        date=result.date,
        source=result.source,
        ranking=[
            BoardRankEntryOut(task_id=entry.task_id, reason=entry.reason)
            for entry in result.ranking
        ],
        generated_at=result.generated_at,
    )


__all__ = ["router"]


# --- focus coaching (#557) ---------------------------------------------------
#
# The Focus page's coaching reads (``coaching/focus.py``). Coaching reads mental
# here, never the other way round.


async def _focus_change(db: AsyncSession, user_id: str, today: date) -> FocusChangeOut:
    return await focus_service.focus_change(db, user_id, today)


async def _focus_next(db: AsyncSession, user_id: str, today: date) -> FocusNextOut:
    return await focus_service.focus_next(db, user_id, today)


class FocusNextAcceptBody(FocusNextAcceptIn):
    """The accept body plus the period the "why" card showed a theme for (#557 T12).

    ``start`` and ``period`` are the Focus page's own period; a theme is matched over
    the same days the card used, so any theme the owner can see carries in.
    """

    start: date | None = None
    period: FocusPeriod | None = None


async def _accept_focus_next(
    db: AsyncSession, user_id: str, today: date, payload: FocusNextAcceptBody
) -> FocusNextAcceptOut:
    return await focus_service.accept_focus_next(
        db,
        user_id,
        today,
        pattern_id=payload.pattern_id,
        theme=payload.theme,
        start=payload.start,
        period=payload.period,
    )


@router.get("/focus/change", response_model=FocusChangeOut)
async def get_focus_change_route(
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> FocusChangeOut:
    """This week's change and whether it is working, as before-vs-since counts."""
    return await _focus_change(db, current_user.id, await user_today(db, current_user.id))


@router.get("/focus/next", response_model=FocusNextOut)
async def get_focus_next_route(
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> FocusNextOut:
    """The one focus pattern to try next, or none before about two weeks of history."""
    return await _focus_next(db, current_user.id, await user_today(db, current_user.id))


@router.post("/focus/next/accept", response_model=FocusNextAcceptOut)
async def accept_focus_next_route(
    payload: FocusNextAcceptBody,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> FocusNextAcceptOut:
    """Carry the pattern (or a "why" theme) into the coming Weekly review."""
    if payload.pattern_id is None and not (payload.theme or "").strip():
        raise HTTPException(status_code=422, detail="Name a pattern_id or a theme")
    try:
        result = await _accept_focus_next(
            db, current_user.id, await user_today(db, current_user.id), payload
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await db.commit()
    return result
