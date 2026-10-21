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

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as user_today
from app.domains.coaching.calibration import (
    CalibrationReadout,
    confidence_calibration,
    task_duration_forecast,
)
from app.domains.coaching.day_line import day_line
from app.domains.coaching.digest import pending_digest
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.dispositions import (
    DayItem,
    PlanVsActual,
    list_day_items,
    plan_vs_actual,
    set_disposition,
    unresolved_day_items,
)
from app.domains.coaching.methods import COACH_METHODS, method_is_enabled
from app.domains.coaching.review import WeeklyReviewDraft
from app.domains.coaching.review import answer_step as answer_review_step
from app.domains.coaching.review import current_review as current_weekly_review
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


class DispositionOut(BaseModel):
    status: str
    reason: str | None = None
    note: str | None = None
    resolved_at: str | None = None


class DayItemOut(BaseModel):
    ref_type: str
    ref_id: str
    title: str
    status: str
    minutes: int | None = None
    disposition: DispositionOut | None = None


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


class DispositionIn(BaseModel):
    ref_type: str
    ref_id: str
    outcome: str
    reason: str | None = None
    note: str | None = Field(default=None, max_length=2000)
    client_action_id: str | None = Field(default=None, max_length=200)
    day: date | None = None


class DispositionResultOut(BaseModel):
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
    kept: int
    moved: int
    dropped: int
    open: int


class WeeklyReviewPatternOut(BaseModel):
    statement: str
    sample_size: int


class WeeklyReviewBehaviourOut(BaseModel):
    text: str
    anchor: str
    bad_day_minimum: str
    if_then: str
    series_id: str | None


class WeeklyReviewCommitmentOut(BaseModel):
    id: str
    what: str
    check_back_at: date | None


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
    change: str | None = None
    behaviour: WeeklyReviewBehaviourOut | None = None
    commitment: WeeklyReviewCommitmentOut | None = None
    as_of: str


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
                kept=draft.numbers.kept,
                moved=draft.numbers.moved,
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
            )
            if draft.pattern is not None
            else None
        ),
        change=draft.change,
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
        commitment=(
            WeeklyReviewCommitmentOut(
                id=draft.commitment.id,
                what=draft.commitment.what,
                check_back_at=draft.commitment.check_back_at,
            )
            if draft.commitment is not None
            else None
        ),
        as_of=draft.as_of.isoformat(),
    )


class CalibrationReadoutOut(BaseModel):
    forecast: str
    sample_size: int
    median_actual_over_planned: float | None
    wrong_count: int
    definition: str


class CalibrationOut(BaseModel):
    task_duration: CalibrationReadoutOut
    confidence: CalibrationReadoutOut


NEXT_STEP: dict[str, str] = {
    "done": "That counts.",
    "moved": "It moves with a reason, not silently.",
    "dropped": "Dropped cleanly. Name what replaces it if something does.",
}


# --- mappers -----------------------------------------------------------------


def _disposition_out(disposition: CoachingDisposition | None) -> DispositionOut | None:
    if disposition is None:
        return None
    return DispositionOut(
        status=disposition.status,
        reason=disposition.reason,
        note=disposition.note,
        resolved_at=disposition.resolved_at.isoformat() if disposition.resolved_at else None,
    )


def _item_out(item: DayItem) -> DayItemOut:
    return DayItemOut(
        ref_type=item.ref_type,
        ref_id=item.ref_id,
        title=item.title,
        status=item.status,
        minutes=item.minutes,
        disposition=_disposition_out(item.disposition),
    )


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


def _calibration_out(readout: CalibrationReadout) -> CalibrationReadoutOut:
    """The diagnostic readout, with the rule stated alongside the numbers.

    Deliberately no score, target or kept-rate: the client renders what the
    server computed and computes nothing itself.
    """
    return CalibrationReadoutOut(
        forecast=readout.forecast,
        sample_size=readout.sample_size,
        median_actual_over_planned=readout.median_actual_over_planned,
        wrong_count=readout.wrong_count,
        definition=readout.definition,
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
    """The day's items with their dispositions and the honest plan-vs-actual."""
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


@router.get("/calibration", response_model=CalibrationOut)
async def get_calibration_route(
    since: date | None = Query(
        default=None, description="Earliest local completion date for the duration forecast."
    ),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> CalibrationOut:
    """The coach's own forecast error: task duration and stated confidence (#193).

    A read only. Both readouts are owner-scoped and honest about an empty
    sample: ``sample_size=0`` and a ``null`` median, never a guessed number.
    """
    duration = await task_duration_forecast(db, current_user.id, since=since)
    confidence = await confidence_calibration(db, current_user.id)
    return CalibrationOut(
        task_duration=_calibration_out(duration),
        confidence=_calibration_out(confidence),
    )


@router.post("/dispositions", response_model=DispositionResultOut)
async def create_disposition_route(
    payload: DispositionIn,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> DispositionResultOut:
    """Resolve one item. ``done`` is one tap; moved/dropped need a reason."""
    try:
        disposition = await set_disposition(
            db,
            current_user.id,
            ref_type=payload.ref_type,
            ref_id=payload.ref_id,
            status=payload.outcome,
            reason=payload.reason,
            note=payload.note,
            day=payload.day,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    on = await _resolve_date(db, current_user.id, payload.day)
    items = await list_day_items(db, current_user.id, on)
    item = next(
        (
            candidate
            for candidate in items
            if candidate.ref_type == payload.ref_type and candidate.ref_id == payload.ref_id
        ),
        None,
    )
    line = await day_line(db, current_user.id, today=on)
    return DispositionResultOut(
        item=_item_out(item)
        if item is not None
        else DayItemOut(
            ref_type=payload.ref_type,
            ref_id=payload.ref_id,
            title=disposition.ref_type,
            status=disposition.status,
            disposition=_disposition_out(disposition),
        ),
        next_step=NEXT_STEP.get(disposition.status, "Noted."),
        day_line=line.text if line is not None else None,
    )


@router.post("/check-backs/{suggestion_id}/skip", response_model=SkipOut)
async def skip_check_back_route(
    suggestion_id: str,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
) -> SkipOut:
    """Defer a check-back one day without resolving or ignoring the promise."""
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
    digest = await pending_digest(db, current_user.id, today=on)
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
    """The resumable weekly review (#188), created on first read.

    Defaults to the most recently completed user-local week; a draft is never
    for a week still in progress, because its numbers would move under it.
    """
    draft = await current_weekly_review(db, current_user.id, week_start=week_start)
    await db.commit()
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


__all__ = ["router"]
