"""The weekly review (#188): four steps, one behaviour.

The review is a rewrite of the weekly surface, not a second review (design
record §5.8, Slice 3). It is four steps and stops:

1. **What happened** — counts of planned / done / moved / dropped / open. It is
   never a score, a rate or a streak.
2. **One pattern** — a single observation with its sample size stated out loud
   (Ruling 3). The count is the honesty; there is no calendar window.
3. **One change** — exactly one sentence, chosen by the user.
4. **Next week's behaviour** — the smallest behaviour, its anchor, its bad-day
   minimum and its if–then (WOOP's last panel, Ruling 2). This step is the only
   write: it creates one ``SlotSeries`` (a behaviour *is* a series, not a new
   object) and one ``CoachBehaviourContract`` (anchor/minimum/if–then). There is
   no fifth turn; step 5 means complete.

A draft is resumable, because each answered step is persisted by moving
``step`` forward. Re-answering a step replaces that step's data; step four in
particular reuses its own series and contract, so a retry can never produce a
second behaviour.

Why the series starts the following week: the draft always reviews a *completed*
week, so the behaviour is the one the user is about to live. The series carries a
placeholder Monday 09:00 slot — the anchor text is the real cue, and the user can
retime the block; the contract row keeps the anchor, minimum and if–then that a
recurrence rule cannot express.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today as user_today
from app.core.time import week_span
from app.domains.coaching import dispositions as dispositions_service
from app.domains.coaching.reasons import REASON_MEANINGS, Reason
from app.domains.coaching.review_models import (
    REVIEW_COMPLETE_STEP,
    REVIEW_FIRST_STEP,
    REVIEW_LAST_STEP,
    CoachBehaviourContract,
    CoachWeeklyReview,
)
from app.domains.planner import service as planner_service
from app.domains.planner.models import SlotSeries

logger = logging.getLogger(__name__)

#: The weekday the review's behaviour series materializes on (Monday), and the
#: placeholder time/duration until the user retimes it. Kept as constants so a
#: test can pin the invented part rather than re-derive it.
BEHAVIOUR_WEEKDAY = 0
BEHAVIOUR_START_TIME = time(9, 0)
BEHAVIOUR_DURATION_MINUTES = 30

#: The reason mix needs at least two resolved items before it is a *pattern*;
#: one item is an anecdote (Ruling 3 says the count may be small, not that one is
#: a pattern).
PATTERN_MINIMUM = 2


@dataclass(frozen=True, slots=True)
class WeeklyReviewNumbers:
    """The week's counts. Deliberately no percentage, score or target."""

    planned: int
    done: int
    moved: int
    dropped: int
    open: int


@dataclass(frozen=True, slots=True)
class WeeklyReviewPattern:
    """One observation, always stated with the sample it came from."""

    statement: str
    sample_size: int


@dataclass(frozen=True, slots=True)
class WeeklyReviewBehaviour:
    """The WOOP contract: what, when/where, the bad-day floor, the if–then."""

    text: str
    anchor: str
    bad_day_minimum: str
    if_then: str
    series_id: str | None


@dataclass(frozen=True, slots=True)
class WeeklyReviewDraft:
    """Everything the surface needs to render one step and resume the next."""

    id: str | None
    week_start: date
    week_end: date
    step: int
    numbers: WeeklyReviewNumbers | None
    pattern: WeeklyReviewPattern | None
    change: str | None
    behaviour: WeeklyReviewBehaviour | None
    as_of: datetime


# --- week arithmetic ---------------------------------------------------------


def _normalise_week(week_start: date) -> date:
    """Snap any date to the Monday of its ISO week."""
    return week_span(week_start)[0]


def _default_review_week(today: date) -> date:
    """The week the review defaults to.

    Sunday is the weekly moment: the reflection for the week that is ending has
    been generated and the review is offered beside it, so that week is already
    the subject of the review. Every other day reviews the week that ended on
    the previous Sunday.

    Only the weekly moment looks at the current week; a review started any other
    day is for a completed week, so its numbers cannot move under the draft.
    """
    monday = week_span(today)[0]
    return monday if today.weekday() == 6 else monday - timedelta(days=7)


def _week_days(week_start: date) -> list[date]:
    return [week_start + timedelta(days=offset) for offset in range(7)]


# --- the read ----------------------------------------------------------------


def _bucket(item: dispositions_service.DayItem) -> str:
    """Exactly one bucket per item, matching the day loop's own resolution rule.

    A disposition wins over the planner's guess (a block the sweep marked
    ``missed`` but the user resolved ``done`` counts as done), mirroring
    ``_is_resolved``.
    """
    if item.disposition is not None:
        if item.disposition.status == "moved":
            return "moved"
        if item.disposition.status == "dropped":
            return "dropped"
        if item.disposition.status == "done":
            return "done"
    if item.status == "done":
        return "done"
    return "open"


async def _week_evidence(
    db: AsyncSession, user_id: str, week_start: date
) -> tuple[WeeklyReviewNumbers, WeeklyReviewPattern]:
    """Counts plus one honestly-sampled pattern, from the week's own records.

    The pattern prefers the closed reason vocabulary (a dropped item always has
    one), then the weekday the unfinished items fell on, then the plain
    done-of-planned count. Every branch states its sample size; a silent week
    says so instead of inventing an observation.
    """
    counts = {"done": 0, "moved": 0, "dropped": 0, "open": 0}
    planned = 0
    reasons: list[Reason] = []
    unfinished_by_weekday: dict[int, int] = {}

    for day in _week_days(week_start):
        for item in await dispositions_service.list_day_items(db, user_id, day):
            planned += 1
            bucket = _bucket(item)
            counts[bucket] += 1
            disposition = item.disposition
            if bucket in ("moved", "dropped") and disposition is not None and disposition.reason:
                try:
                    reasons.append(Reason(disposition.reason))
                except ValueError:
                    logger.debug("Unknown stored reason %r", disposition.reason)
            if bucket != "done":
                unfinished_by_weekday[day.weekday()] = (
                    unfinished_by_weekday.get(day.weekday(), 0) + 1
                )

    numbers = WeeklyReviewNumbers(
        planned=planned,
        done=counts["done"],
        moved=counts["moved"],
        dropped=counts["dropped"],
        open=counts["open"],
    )
    return numbers, _pattern(planned, counts["done"], reasons, unfinished_by_weekday)


def _pattern(
    planned: int,
    done: int,
    reasons: list[Reason],
    unfinished_by_weekday: Mapping[int, int],
) -> WeeklyReviewPattern:
    """The single pattern, with its occurrence count, or a truthful fallback."""
    if planned == 0:
        return WeeklyReviewPattern(
            statement="Nothing was planned this week, so there is no pattern to name.",
            sample_size=0,
        )

    if len(reasons) >= PATTERN_MINIMUM:
        tallies: dict[Reason, int] = {}
        for reason in reasons:
            tallies[reason] = tallies.get(reason, 0) + 1
        dominant, count = max(tallies.items(), key=lambda pair: pair[1])
        if count >= PATTERN_MINIMUM:
            return WeeklyReviewPattern(
                statement=(
                    f"{count} of the {len(reasons)} items you resolved with a reason "
                    f"this week say {REASON_MEANINGS[dominant]}."
                ),
                sample_size=len(reasons),
            )

    unfinished = sum(unfinished_by_weekday.values())
    if unfinished >= PATTERN_MINIMUM and unfinished_by_weekday:
        weekday, count = max(unfinished_by_weekday.items(), key=lambda pair: pair[1])
        if count >= PATTERN_MINIMUM:
            name = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[
                weekday
            ]
            return WeeklyReviewPattern(
                statement=(
                    f"{count} of the {unfinished} items you did not keep this week were on {name}."
                ),
                sample_size=unfinished,
            )

    return WeeklyReviewPattern(
        statement=f"You completed {done} of the {planned} items the week asked of you.",
        sample_size=planned,
    )


async def _load_review(
    db: AsyncSession, user_id: str, week_start: date
) -> CoachWeeklyReview | None:
    result = await db.execute(
        select(CoachWeeklyReview).where(
            CoachWeeklyReview.user_id == user_id,
            CoachWeeklyReview.week_start == week_start,
        )
    )
    return result.scalar_one_or_none()


async def _create_review(db: AsyncSession, user_id: str, week_start: date) -> CoachWeeklyReview:
    """Create the draft on first read, with its numbers and pattern computed once."""
    numbers, pattern = await _week_evidence(db, user_id, week_start)
    row = CoachWeeklyReview(
        user_id=user_id,
        week_start=week_start,
        step=REVIEW_FIRST_STEP,
        numbers={
            "planned": numbers.planned,
            "done": numbers.done,
            "moved": numbers.moved,
            "dropped": numbers.dropped,
            "open": numbers.open,
        },
        pattern={"statement": pattern.statement, "sample_size": pattern.sample_size},
    )
    db.add(row)
    await db.flush()
    write_effect(EffectResource.coaching)
    logger.info("Weekly review started user=%s week=%s", user_id, week_start)
    return row


def _numbers_from_row(row: CoachWeeklyReview) -> WeeklyReviewNumbers | None:
    if not row.numbers:
        return None
    return WeeklyReviewNumbers(
        planned=int(row.numbers.get("planned", 0)),
        # Pre-rename drafts stored the done count under "kept"; read it once.
        done=int(row.numbers.get("done", row.numbers.get("kept", 0))),
        moved=int(row.numbers.get("moved", 0)),
        dropped=int(row.numbers.get("dropped", 0)),
        open=int(row.numbers.get("open", 0)),
    )


def _pattern_from_row(row: CoachWeeklyReview) -> WeeklyReviewPattern | None:
    if not row.pattern:
        return None
    return WeeklyReviewPattern(
        statement=str(row.pattern.get("statement", "")),
        sample_size=int(row.pattern.get("sample_size", 0)),
    )


def _behaviour_from_row(row: CoachWeeklyReview) -> WeeklyReviewBehaviour | None:
    if not row.behaviour:
        return None
    return WeeklyReviewBehaviour(
        text=str(row.behaviour.get("text", "")),
        anchor=str(row.behaviour.get("anchor", "")),
        bad_day_minimum=str(row.behaviour.get("bad_day_minimum", "")),
        if_then=str(row.behaviour.get("if_then", "")),
        series_id=row.behaviour.get("series_id"),
    )


async def _to_draft(db: AsyncSession, user_id: str, row: CoachWeeklyReview) -> WeeklyReviewDraft:
    return WeeklyReviewDraft(
        id=row.id,
        week_start=row.week_start,
        week_end=row.week_start + timedelta(days=6),
        step=row.step,
        numbers=_numbers_from_row(row),
        pattern=_pattern_from_row(row),
        change=row.change,
        behaviour=_behaviour_from_row(row),
        as_of=datetime.now(UTC),
    )


async def _resolve_week(db: AsyncSession, user_id: str, week_start: date | None) -> date:
    """The week a read or a start is about: an explicit week, or the default."""
    if week_start is not None:
        return _normalise_week(week_start)
    return _default_review_week(await user_today(db, user_id))


async def current_review(
    db: AsyncSession, user_id: str, *, week_start: date | None = None
) -> WeeklyReviewDraft:
    """The resumable draft for a week, created when one does not exist yet.

    This is the start path — the button, an answered step, or the Capability —
    not a page read: reading must not conjure a review the user never opened.
    Defaults to :func:`_default_review_week`.
    """
    start = await _resolve_week(db, user_id, week_start)
    row = await _load_review(db, user_id, start)
    if row is None:
        row = await _create_review(db, user_id, start)
    return await _to_draft(db, user_id, row)


async def read_review(
    db: AsyncSession, user_id: str, *, week_start: date | None = None
) -> WeeklyReviewDraft | None:
    """The draft for a week if one exists; a read never creates it.

    The surface asks before it offers to start, so opening the journal must not
    create a review the user never began. Only :func:`current_review` writes the
    row.
    """
    row = await _load_review(db, user_id, await _resolve_week(db, user_id, week_start))
    if row is None:
        return None
    return await _to_draft(db, user_id, row)


# --- the write ---------------------------------------------------------------


def _required(answer: Mapping[str, object], key: str) -> str:
    value = answer.get(key)
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise ValueError(f"Step 4 needs '{key}'.")
    return text


async def _load_contract(
    db: AsyncSession, user_id: str, week_start: date
) -> CoachBehaviourContract | None:
    result = await db.execute(
        select(CoachBehaviourContract).where(
            CoachBehaviourContract.user_id == user_id,
            CoachBehaviourContract.week_start == week_start,
        )
    )
    return result.scalars().first()


def _contract_notes(anchor: str, bad_day_minimum: str, if_then: str) -> str:
    return (
        f"Anchor: {anchor}\n"
        f"Bad-day minimum: {bad_day_minimum}\n"
        f"If–then: {if_then}\n"
        "Set in the weekly review."
    )


async def _ensure_series(
    db: AsyncSession,
    user_id: str,
    contract: CoachBehaviourContract | None,
    *,
    text: str,
    anchor: str,
    bad_day_minimum: str,
    if_then: str,
    start_date: date,
    end_date: date,
) -> SlotSeries:
    """The behaviour's home: an ordinary ``SlotSeries``, created or retitled.

    The recurrence rule is the planner's, not this module's: the contract adds
    only what a rule cannot express. Re-answering reuses the same series, so a
    retry is a title/notes update rather than a second behaviour.
    """
    notes = _contract_notes(anchor, bad_day_minimum, if_then)
    if contract is not None and contract.series_id:
        result = await db.execute(
            select(SlotSeries).where(
                SlotSeries.user_id == user_id,
                SlotSeries.id == contract.series_id,
            )
        )
        series = result.scalar_one_or_none()
        if series is not None:
            series.title = text
            series.notes = notes
            await db.flush()
            write_effect(EffectResource.coaching)
            write_effect(EffectResource.day_plan)
            return series

    series = await planner_service.create_series(
        db,
        user_id,
        title=text,
        block_type="focus",
        life_area="personal",
        start_date=start_date,
        start_time=BEHAVIOUR_START_TIME,
        duration_minutes=BEHAVIOUR_DURATION_MINUTES,
        recurrence={
            "freq": "weekly",
            "weekdays": [BEHAVIOUR_WEEKDAY],
            "interval": 1,
            "until": end_date,
        },
        source="coaching_review",
        notes=notes,
    )
    write_effect(EffectResource.coaching)
    write_effect(EffectResource.day_plan)
    return series


async def _apply_behaviour(
    db: AsyncSession,
    user_id: str,
    row: CoachWeeklyReview,
    answer: Mapping[str, object],
) -> None:
    """Step four: one series and one contract — both idempotent."""
    text = _required(answer, "text")
    anchor = _required(answer, "anchor")
    bad_day_minimum = _required(answer, "bad_day_minimum")
    if_then = _required(answer, "if_then")

    behaviour_start = row.week_start + timedelta(days=7)
    behaviour_end = row.week_start + timedelta(days=13)
    contract = await _load_contract(db, user_id, row.week_start)
    series = await _ensure_series(
        db,
        user_id,
        contract,
        text=text,
        anchor=anchor,
        bad_day_minimum=bad_day_minimum,
        if_then=if_then,
        start_date=behaviour_start,
        end_date=behaviour_end,
    )
    if contract is None:
        contract = CoachBehaviourContract(
            user_id=user_id,
            week_start=row.week_start,
            behaviour=text,
            anchor=anchor,
            bad_day_minimum=bad_day_minimum,
            if_then=if_then,
            series_id=series.id,
        )
        db.add(contract)
    else:
        contract.behaviour = text
        contract.anchor = anchor
        contract.bad_day_minimum = bad_day_minimum
        contract.if_then = if_then
        contract.series_id = series.id
    await db.flush()
    write_effect(EffectResource.coaching)

    row.behaviour = {
        "text": text,
        "anchor": anchor,
        "bad_day_minimum": bad_day_minimum,
        "if_then": if_then,
        "series_id": series.id,
    }
    await db.flush()


async def _ensure_numbers(db: AsyncSession, user_id: str, row: CoachWeeklyReview) -> None:
    if row.numbers is not None:
        return
    numbers, _ = await _week_evidence(db, user_id, row.week_start)
    row.numbers = {
        "planned": numbers.planned,
        "done": numbers.done,
        "moved": numbers.moved,
        "dropped": numbers.dropped,
        "open": numbers.open,
    }
    await db.flush()


async def _ensure_pattern(db: AsyncSession, user_id: str, row: CoachWeeklyReview) -> None:
    if row.pattern is not None:
        return
    _, pattern = await _week_evidence(db, user_id, row.week_start)
    row.pattern = {"statement": pattern.statement, "sample_size": pattern.sample_size}
    await db.flush()


async def answer_step(
    db: AsyncSession,
    user_id: str,
    week_start: date,
    step: int,
    answer: Mapping[str, object] | None = None,
) -> WeeklyReviewDraft:
    """Answer one step and persist it; out-of-order answers are refused.

    The current step and the one immediately before it are allowed, so a
    retried request (or a correction of the answer just given) is safe without
    letting the review skip ahead. Step five is complete and accepts no answer.
    """
    if step not in range(REVIEW_FIRST_STEP, REVIEW_LAST_STEP + 1):
        raise ValueError("The weekly review has four answerable steps.")

    draft = await current_review(db, user_id, week_start=week_start)
    row = await _load_review(db, user_id, draft.week_start)
    if row is None:  # pragma: no cover - current_review just created it
        raise ValueError("The weekly review could not be loaded.")

    allowed = {row.step}
    if row.step - 1 >= REVIEW_FIRST_STEP:
        allowed.add(row.step - 1)
    if step not in allowed:
        if row.step > step:
            raise ValueError(f"Step {step} is already behind the review; resume at {row.step}.")
        raise ValueError(f"Answer step {row.step} first.")

    payload: Mapping[str, object] = answer or {}

    if step == 1:
        await _ensure_numbers(db, user_id, row)
        row.step = max(row.step, 2)
    elif step == 2:
        await _ensure_pattern(db, user_id, row)
        if not row.pattern or row.pattern.get("sample_size") is None:
            raise ValueError("There is no pattern with a sample size to confirm yet.")
        row.step = max(row.step, 3)
    elif step == 3:
        change = payload.get("change")
        text = change.strip() if isinstance(change, str) else ""
        if not text:
            raise ValueError("Step 3 needs the one change you want to make.")
        row.change = text
        row.step = max(row.step, 4)
    else:
        await _apply_behaviour(db, user_id, row, payload)
        row.step = REVIEW_COMPLETE_STEP

    await db.flush()
    write_effect(EffectResource.coaching)
    return await _to_draft(db, user_id, row)


__all__ = [
    "BEHAVIOUR_DURATION_MINUTES",
    "BEHAVIOUR_START_TIME",
    "BEHAVIOUR_WEEKDAY",
    "WeeklyReviewBehaviour",
    "WeeklyReviewDraft",
    "WeeklyReviewNumbers",
    "WeeklyReviewPattern",
    "answer_step",
    "current_review",
    "read_review",
]
