"""Coaching on focus (#557): focus patterns, this week's change, the carry-in and the lesson offer.

Coaching reads mental, never the other way round: this module reads mental's
batched focus facts (``reality_overlay.load_focus_facts``), its pause themes
(``pause_themes.read_theme_summary``) and the ``FocusPause`` rows. Nothing under
``app/domains/mental`` imports coaching.

**Focus patterns** are Coaching Signals: deterministic, each stated with its sample
size, each with a minimum below which it stays silent, each carrying one proposed
change and a ``source`` (kind plus measure) so the change made from it can be
checked later. Three detectors, all over the last ``HISTORY_DAYS`` completed days,
and all silent before ``MIN_HISTORY_DAYS`` of focus history:

- **timing** — clean blocks by time of day ("Morning blocks clean 9 of 11;
  afternoon 3 of 9."), measured as ``clean_blocks`` in the weaker slot;
- **breaker app** — the app that broke the most recent blocks ("Instagram broke 4
  of your last 6 focus blocks."), measured as ``app_breaks``;
- **pause theme** — the top "why" theme ("17 of your 51 answers at the pause: …"),
  measured as ``theme_answers``.

Consent: every focus pattern reads day-plan structure, so
``detect_focus_patterns`` — the one path every detector read goes through (the
signal read, "Next to try", the review's step 2, a carry-in by id) — returns
nothing while ``calendar_timetable`` is off.

On the page and in the review, one pattern is picked by the one-signal rule's
selection order alone (priority, then id), ignoring raise state: the chat opener
and the board raise the same signals and start their cooldown, and that must not
blank "Next to try". That pick is a pure read — it writes no signal state.

**This week's change** is the behaviour contract whose ``week_start`` is the
Monday *before* the current week (a contract's week is the week that was
reviewed; its behaviour runs the following week — the same reading as mental's
pause context). "Before" is the reviewed week; "since" runs from the current
Monday to today. Both are counts over the measure of the pattern the change came
from, or in-focus opens and minutes when the change was typed freely.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import local_day_window_utc, user_tz, week_span
from app.domains.coaching import day_items as day_items_service
from app.domains.coaching.context import CoachContext
from app.domains.coaching.focus_models import (
    FocusChangeContract,
    FocusChangeOut,
    FocusCount,
    FocusNextAcceptOut,
    FocusNextOut,
    FocusPatternOut,
    LessonOfferOut,
    PatternSource,
)
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reasons import Reason
from app.domains.coaching.review_models import (
    REVIEW_FIRST_STEP,
    CoachBehaviourContract,
    CoachWeeklyReview,
)
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.memory.models import Memory
from app.domains.memory.service import remember
from app.domains.mental.focus_week import period_bounds
from app.domains.mental.models import FocusPause
from app.domains.mental.pause_themes import MIN_ANSWERS, read_theme_summary
from app.domains.mental.reality_overlay import FocusBlockFact, FocusFacts, load_focus_facts
from app.domains.mental.schemas import FocusPeriod, FocusTheme
from app.domains.planner.models import DELETED_STATUS, TimeBlock
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read

logger = logging.getLogger(__name__)

#: How far back the detectors look (completed days before today).
HISTORY_DAYS = 28
#: "Next to try" stays empty until the first counted focus block is this old.
MIN_HISTORY_DAYS = 14

#: Timing: each compared slot needs this many blocks, and the clean shares must
#: differ by at least this much, before the slots are a pattern.
TIMING_MIN_PER_SLOT = 5
TIMING_MIN_GAP = 0.3
#: Breaker app: the last this-many blocks are the sample …
BREAKER_SAMPLE = 6
#: … and one app must have broken at least this many of them.
BREAKER_MIN_BREAKS = 3
#: Pause theme: the top theme needs this many answers (and the period MIN_ANSWERS).
THEME_MIN_COUNT = 3

#: A change is judged held at the review only when "since" covers this many days.
LESSON_MIN_DAYS = 5

TIMING_KIND = "focus_timing"
BREAKER_KIND = "focus_breaker_app"
THEME_KIND = "focus_pause_theme"

#: The measures that make a change a focus change; anything else (a planning
#: pattern, or no pattern) is judged by the default in-focus distraction.
FOCUS_MEASURES = frozenset({"clean_blocks", "app_breaks", "theme_answers"})

_SLOTS = ("morning", "afternoon", "evening")
_REF_ID_MAX = 64


@dataclass(frozen=True, slots=True)
class FocusDetection:
    """One focus pattern: the Signal the framework selects, and its page shape."""

    signal: Signal
    pattern: FocusPatternOut


# --- small helpers ----------------------------------------------------------------


def _slot(hour: int) -> str:
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    return "evening"


def _local_day(instant: datetime, tz: ZoneInfo) -> date:
    return instant.astimezone(tz).date()


def _breaker(block: FocusBlockFact) -> str | None:
    """The app that broke a block: the in-block open with the most time inside it."""
    if not block.opens:
        return None
    opened = {id(session) for session in block.opens}
    seconds: Counter[str] = Counter()
    for session, share in block.slips:
        if id(session) in opened:
            seconds[session.label] += share
    if not seconds:
        return block.opens[0].label
    # Most seconds; ties go to the alphabetically first label (deterministic).
    return min(seconds.items(), key=lambda item: (-item[1], item[0]))[0]


def _ratio(count: FocusCount) -> float | None:
    if count.of:
        return count.count / count.of
    return None


def _per_day(value: int | None, days: int) -> float:
    return (value or 0) / max(days, 1)


def _detection(
    *,
    kind: str,
    ref_type: str,
    ref_id: str,
    statement: str,
    sample_size: int,
    minimum: int,
    proposed_change: str,
    source: PatternSource,
    reason: Reason | None = None,
) -> FocusDetection:
    signal = Signal(
        kind=kind,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=sample_size,
        minimum=minimum,
        statement=statement,
        question=f"Want to make this next week's change: {proposed_change}",
        cooldown=COOLDOWN_PATTERN,
        ref_type=ref_type,
        ref_id=ref_id[:_REF_ID_MAX],
    )
    pattern = FocusPatternOut(
        id=signal.id,
        statement=statement,
        sample_size=sample_size,
        proposed_change=proposed_change,
        source=source,
        reason=reason,
    )
    return FocusDetection(signal=signal, pattern=pattern)


# --- the detectors ----------------------------------------------------------------


def _timing(blocks: Sequence[FocusBlockFact], tz: ZoneInfo) -> FocusDetection | None:
    """Clean blocks by time of day: the best slot against the weakest."""
    tallies = {slot: [0, 0] for slot in _SLOTS}
    for block in blocks:
        tally = tallies[_slot(block.start.astimezone(tz).hour)]
        tally[1] += 1
        if not block.opens:
            tally[0] += 1
    eligible = [
        (slot, clean, total)
        for slot, (clean, total) in tallies.items()
        if total >= TIMING_MIN_PER_SLOT
    ]
    if len(eligible) < 2:
        return None
    best = max(eligible, key=lambda row: (row[1] / row[2], row[2]))
    worst = min(eligible, key=lambda row: (row[1] / row[2], -row[2]))
    if best[1] / best[2] - worst[1] / worst[2] < TIMING_MIN_GAP:
        return None
    slot, clean, total = worst
    return _detection(
        kind=TIMING_KIND,
        ref_type="focus_slot",
        ref_id=slot,
        statement=(
            f"{best[0].capitalize()} blocks clean {best[1]} of {best[2]}; "
            f"{slot} {clean} of {total}."
        ),
        sample_size=best[2] + total,
        minimum=2 * TIMING_MIN_PER_SLOT,
        proposed_change=(
            f"Put your hardest focus block in the {best[0]}, and give {slot} blocks "
            "one small first step written down before they start."
        ),
        source=PatternSource(kind="timing", measure="clean_blocks", subject=slot),
    )


def _breaker_app(blocks: Sequence[FocusBlockFact]) -> FocusDetection | None:
    """The app that broke the most of the last ``BREAKER_SAMPLE`` blocks."""
    recent = sorted(blocks, key=lambda block: block.start)[-BREAKER_SAMPLE:]
    if len(recent) < BREAKER_SAMPLE:
        return None
    broken = Counter(label for block in recent if (label := _breaker(block)) is not None)
    if not broken:
        return None
    label, count = min(broken.items(), key=lambda item: (-item[1], item[0]))
    if count < BREAKER_MIN_BREAKS:
        return None
    return _detection(
        kind=BREAKER_KIND,
        ref_type="focus_app",
        ref_id=label,
        statement=f"{label} broke {count} of your last {len(recent)} focus blocks.",
        sample_size=len(recent),
        minimum=BREAKER_SAMPLE,
        proposed_change=(
            f"Before each focus block, put {label} out of reach: log out, "
            "or move it off your home screen."
        ),
        source=PatternSource(kind="breaker_app", measure="app_breaks", subject=label),
    )


def _theme_change(theme: FocusTheme) -> str:
    """The one change a theme proposes, in Weekly review terms."""
    if theme.idea is not None and theme.idea.action == "make_change":
        return theme.idea.text
    if theme.reason in {Reason.unclear.value, Reason.too_hard.value}:
        return "Before each block, write the first small step on the task."
    if theme.reason == Reason.capacity.value:
        return "Put a short break before your hardest block, and keep that block short."
    if theme.reason in {Reason.no_cue.value, Reason.avoidance.value}:
        return "Put the phone out of reach for the first ten minutes of each block."
    return (
        f"When “{theme.label}” pulls you away during focus, write it on a note "
        "and go back to the block."
    )


def _theme_reason(value: str | None) -> Reason | None:
    if not value:
        return None
    try:
        return Reason(value)
    except ValueError:
        return None


def _theme_detection(theme: FocusTheme, answer_count: int) -> FocusDetection:
    return _detection(
        kind=THEME_KIND,
        ref_type="focus_theme",
        ref_id=theme.label,
        statement=f"{theme.count} of your {answer_count} answers at the pause: “{theme.label}”.",
        sample_size=answer_count,
        minimum=MIN_ANSWERS,
        proposed_change=_theme_change(theme),
        source=PatternSource(kind="pause_theme", measure="theme_answers", subject=theme.label),
        reason=_theme_reason(theme.reason),
    )


def _window(today: date) -> tuple[date, date]:
    """The detectors' completed days: ``HISTORY_DAYS`` up to yesterday."""
    return today - timedelta(days=HISTORY_DAYS), today - timedelta(days=1)


async def _has_history(db: AsyncSession, user_id: str, today: date, tz: ZoneInfo) -> bool:
    """True once the first focus block that was not dropped is ``MIN_HISTORY_DAYS`` old."""
    first = (
        await db.execute(
            select(func.min(TimeBlock.starts_at)).where(
                TimeBlock.user_id == user_id,
                TimeBlock.block_type == "focus",
                TimeBlock.status.not_in(("cancelled", DELETED_STATUS)),
            )
        )
    ).scalar_one_or_none()
    if first is None:
        return False
    if first.tzinfo is None:
        first = first.replace(tzinfo=UTC)
    return (today - _local_day(first, tz)).days >= MIN_HISTORY_DAYS


async def detect_focus_patterns(
    db: AsyncSession, user_id: str, today: date, *, now: datetime | None = None
) -> list[FocusDetection]:
    """Every grounded focus pattern, or none before ``MIN_HISTORY_DAYS`` of history.

    Consent: focus blocks are day-plan structure, so every focus pattern sits under
    ``calendar_timetable`` like the other planner-derived reads. The check lives
    here because every path that shows a focus pattern goes through this read.
    """
    if not await may_use_focus(db, user_id):
        return []
    tz = await user_tz(db, user_id)
    if not await _has_history(db, user_id, today, tz):
        return []
    first, last = _window(today)
    facts = await load_focus_facts(db, user_id, first, last, now=now)
    blocks = [block for block in facts.blocks if block.counts]
    found: list[FocusDetection] = []
    for detection in (_timing(blocks, tz), _breaker_app(blocks)):
        if detection is not None:
            found.append(detection)
    why = await read_theme_summary(db, user_id, first, last)
    if why.themes and why.themes[0].count >= THEME_MIN_COUNT:
        found.append(_theme_detection(why.themes[0], why.answer_count))
    return [detection for detection in found if detection.signal.is_grounded]


async def focus_pattern_read(ctx: CoachContext) -> Sequence[Signal]:
    """The focus patterns as a ``SignalRead`` on ``SIGNAL_READS`` (consent is checked inside)."""
    detections = await detect_focus_patterns(ctx.db, ctx.user_id, ctx.today)
    return tuple(detection.signal for detection in detections)


async def select_focus_pattern(
    db: AsyncSession, user_id: str, today: date, *, now: datetime | None = None
) -> FocusPatternOut | None:
    """The one focus pattern for the page and the review, or ``None``.

    Chosen by the one-signal rule's selection order alone (priority, due date, id),
    ignoring the raise cooldown: a pattern the chat opener or the board raised is in
    its cooldown there, not here. A pattern the owner silenced ("Not now", or
    ignored twice) stays silenced here too until its suppression ends. A pure read:
    no signal state is written.
    """
    detections = await detect_focus_patterns(db, user_id, today, now=now)
    silenced = await _silenced(db, user_id, [d.signal for d in detections], now=now)
    detections = [d for d in detections if d.signal.id not in silenced]
    if not detections:
        return None
    chosen = min(
        detections,
        key=lambda detection: (
            detection.signal.priority,
            detection.signal.due_at or date.min,
            detection.signal.id,
        ),
    )
    return chosen.pattern


async def _silenced(
    db: AsyncSession, user_id: str, signals: Sequence[Signal], *, now: datetime | None = None
) -> set[str]:
    """Ids of the signals whose suppression has not ended (a read; writes nothing)."""
    if not signals:
        return set()
    now_utc = now or datetime.now(UTC)
    rows = (
        await db.execute(
            select(CoachingSignalState).where(
                CoachingSignalState.user_id == user_id,
                CoachingSignalState.suppressed_until.is_not(None),
            )
        )
    ).scalars()
    until = {
        (row.kind, row.ref_type, row.ref_id): (
            row.suppressed_until
            if row.suppressed_until.tzinfo is not None
            else row.suppressed_until.replace(tzinfo=UTC)
        )
        for row in rows
    }
    return {
        signal.id
        for signal in signals
        if (moment := until.get((signal.kind, signal.ref_type or "", signal.ref_id or "")))
        and moment > now_utc
    }


async def may_use_focus(db: AsyncSession, user_id: str) -> bool:
    """Whether coaching may read focus at all: focus blocks are day-plan structure.

    Every focus pattern, a "why" theme carried in included, sits under the
    ``calendar_timetable`` consent: pauses only happen inside focus blocks.
    """
    return await may_read(db, user_id, ConsentFamily.CALENDAR_TIMETABLE)


async def focus_next(
    db: AsyncSession, user_id: str, today: date, *, now: datetime | None = None
) -> FocusNextOut:
    """``GET /focus/next``: one pattern, or none before about two weeks of history."""
    return FocusNextOut(pattern=await select_focus_pattern(db, user_id, today, now=now))


def _norm(label: str) -> str:
    return " ".join(label.split()).casefold()


async def _theme_from_answers(
    db: AsyncSession, user_id: str, first: date, last: date, wanted: str
) -> tuple[FocusTheme, int] | None:
    """The theme as counted straight from the answers, with no minimum (an explicit choice)."""
    tz = await user_tz(db, user_id)
    start, _ = local_day_window_utc(tz, first)
    _, end = local_day_window_utc(tz, last)
    rows = (
        await db.execute(
            select(FocusPause.theme, FocusPause.reason, FocusPause.answer)
            .where(
                FocusPause.user_id == user_id,
                FocusPause.outcome == "answered",
                FocusPause.occurred_at >= start,
                FocusPause.occurred_at < end,
            )
            .order_by(FocusPause.occurred_at.desc(), FocusPause.id.desc())
        )
    ).all()
    members = [row for row in rows if row.theme and _norm(row.theme) == wanted]
    if not members:
        return None
    reasons = Counter(row.reason for row in members if row.reason)
    theme = FocusTheme(
        label=members[0].theme,
        count=len(members),
        example_quote=members[0].answer or members[0].theme,
        reason=reasons.most_common(1)[0][0] if reasons else None,
    )
    return theme, len(rows)


async def theme_pattern(
    db: AsyncSession,
    user_id: str,
    today: date,
    label: str,
    *,
    start: date | None = None,
    period: FocusPeriod | None = None,
) -> FocusPatternOut | None:
    """A "why" theme as a pattern, matched case-insensitively.

    Matched over the period the "why" card showed (``start`` and ``period``, the
    same bounds mental's card used), else over the ``HISTORY_DAYS`` days up to and
    including today. A theme the card listed matches as the card drew it (its idea
    is the proposed change); an explicit choice below the card's minimum is still
    counted from the answers, so any theme the owner can see carries in.
    """
    if start is not None:
        first, last = period_bounds(start, period or "week")
    else:
        first, last = today - timedelta(days=HISTORY_DAYS - 1), today
    wanted = _norm(label)
    why = await read_theme_summary(db, user_id, first, last)
    for theme in why.themes:
        if _norm(theme.label) == wanted:
            return _theme_detection(theme, why.answer_count).pattern
    counted = await _theme_from_answers(db, user_id, first, last, wanted)
    if counted is None:
        return None
    return _theme_detection(*counted).pattern


async def find_pattern(
    db: AsyncSession,
    user_id: str,
    today: date,
    *,
    pattern_id: str | None = None,
    theme: str | None = None,
    start: date | None = None,
    period: FocusPeriod | None = None,
    now: datetime | None = None,
) -> FocusPatternOut | None:
    """A pattern by its id (from ``/focus/next``) or a "why" theme by its label.

    ``start`` and ``period`` name the period the "why" card showed the theme for.
    ``None`` for either when coaching may not read focus (calendar consent off).
    """
    if not await may_use_focus(db, user_id):
        return None
    if pattern_id:
        for detection in await detect_focus_patterns(db, user_id, today, now=now):
            if detection.signal.id == pattern_id:
                return detection.pattern
        return None
    if theme and theme.strip():
        return await theme_pattern(db, user_id, today, theme, start=start, period=period)
    return None


async def refresh_pattern(
    db: AsyncSession, user_id: str, today: date, stored: dict
) -> FocusPatternOut | None:
    """The carried pattern recomputed now, so its numbers are never frozen early.

    A theme is recounted over the period it was carried from (its ``window``), so
    the review shows the numbers the owner chose it by. ``None`` when a detected
    pattern no longer reaches its minimum, or no answer in that period carries the
    theme any more; the caller then keeps the statement it carried. The caller
    checks consent (:func:`may_use_focus`).
    """
    source = stored.get("source") or {}
    if source.get("kind") == "pause_theme" and source.get("subject"):
        start, period = _window_of(stored)
        return await theme_pattern(
            db, user_id, today, str(source["subject"]), start=start, period=period
        )
    pattern_id = stored.get("pattern_id")
    if not pattern_id:
        return None
    return await find_pattern(db, user_id, today, pattern_id=str(pattern_id))


# --- the carry-in -----------------------------------------------------------------


def _window_of(stored: dict) -> tuple[date | None, FocusPeriod | None]:
    """The ``start`` and ``period`` a theme was carried from, if the row kept them."""
    window = stored.get("window")
    if not isinstance(window, dict) or not window.get("start"):
        return None, None
    try:
        start = date.fromisoformat(str(window["start"]))
    except ValueError:
        return None, None
    period = window.get("period")
    return start, ("month" if period == "month" else "week")


def pattern_dict(
    pattern: FocusPatternOut,
    *,
    carried: bool,
    window: dict | None = None,
) -> dict:
    """How a focus pattern is kept on a review row's ``pattern`` column.

    ``window`` (``{"start", "period"}``) is the period a "why" theme was carried
    from, kept so a refresh recounts it over the same days.
    """
    data: dict = {
        "statement": pattern.statement,
        "sample_size": pattern.sample_size,
        "source": pattern.source.model_dump(),
        "pattern_id": pattern.id,
        "proposed_change": pattern.proposed_change,
        "reason": pattern.reason.value if pattern.reason is not None else None,
    }
    if carried:
        data["carried"] = True
    if window:
        data["window"] = window
    return data


async def carry_into_review(
    db: AsyncSession,
    user_id: str,
    today: date,
    pattern: FocusPatternOut,
    *,
    window: dict | None = None,
) -> date:
    """Put the pattern on the review the owner will be walked through next.

    That is the review the Weekly review opens by default (``review_week`` with no
    week: last week's on every day but Sunday, this week's on Sunday) while it is
    at step 2 or earlier; once it has passed step 2, the following week's. Step 3
    is suggested from the pattern. Only the pattern is stored: a review not yet
    started keeps its numbers unset until it starts, and the pattern's own numbers
    are recomputed whenever the draft is read before step 2 is confirmed. Returns
    the review's ``week_start``.
    """
    week = default_review_week(today)
    row = await _review_row(db, user_id, week)
    while row is not None and row.step > 2:
        week += timedelta(days=7)
        row = await _review_row(db, user_id, week)
    if row is None:
        row = CoachWeeklyReview(user_id=user_id, week_start=week, step=REVIEW_FIRST_STEP)
        db.add(row)
    row.pattern = pattern_dict(pattern, carried=True, window=window)
    await db.flush()
    write_effect(EffectResource.coaching)
    logger.info("Focus pattern carried into review user=%s week=%s", user_id, week)
    return week


async def accept_focus_next(
    db: AsyncSession,
    user_id: str,
    today: date,
    *,
    pattern_id: str | None = None,
    theme: str | None = None,
    start: date | None = None,
    period: FocusPeriod | None = None,
    now: datetime | None = None,
) -> FocusNextAcceptOut:
    """``POST /focus/next/accept``: carry a pattern or a theme into the coming review.

    ``ValueError`` when coaching may not read focus, the pattern is no longer
    showing, or the theme is unknown. A theme keeps the period it was chosen from.
    """
    if not await may_use_focus(db, user_id):
        raise ValueError(
            "Coaching can't use your focus while Calendar and timetable is off in Settings."
        )
    pattern = await find_pattern(
        db, user_id, today, pattern_id=pattern_id, theme=theme, start=start, period=period, now=now
    )
    if pattern is None:
        if pattern_id:
            raise ValueError("That pattern is no longer showing.")
        raise ValueError("That theme is not among your pause answers.")
    window = (
        {"start": start.isoformat(), "period": period or "week"}
        if theme and not pattern_id and start is not None
        else None
    )
    week = await carry_into_review(db, user_id, today, pattern, window=window)
    return FocusNextAcceptOut(week_start=week, pattern=pattern)


def default_review_week(today: date) -> date:
    """The week the Weekly review opens on by default.

    Sunday is the weekly moment, so the week that is ending is the subject; every
    other day reviews the week that ended on the previous Sunday. ``review`` uses
    this same rule (it imports this module, so the rule lives here).
    """
    monday = week_span(today)[0]
    return monday if today.weekday() == 6 else monday - timedelta(days=7)


async def _review_row(db: AsyncSession, user_id: str, week: date) -> CoachWeeklyReview | None:
    return (
        await db.execute(
            select(CoachWeeklyReview).where(
                CoachWeeklyReview.user_id == user_id,
                CoachWeeklyReview.week_start == week,
            )
        )
    ).scalar_one_or_none()


# --- this week's change -----------------------------------------------------------


async def _contract(
    db: AsyncSession, user_id: str, reviewed: date
) -> CoachBehaviourContract | None:
    """The behaviour set in the review of ``reviewed`` (latest wins, as the pause reads it)."""
    return (
        (
            await db.execute(
                select(CoachBehaviourContract)
                .where(
                    CoachBehaviourContract.user_id == user_id,
                    CoachBehaviourContract.week_start == reviewed,
                )
                .order_by(
                    CoachBehaviourContract.updated_at.desc(),
                    CoachBehaviourContract.created_at.desc(),
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )


DEFAULT_SOURCE = PatternSource(kind="planning", measure="in_focus_distraction")


async def change_source(db: AsyncSession, user_id: str, reviewed: date) -> PatternSource:
    """The measure a change is judged by: its review's focus pattern, else the default."""
    row = await _review_row(db, user_id, reviewed)
    stored = (row.pattern or {}).get("source") if row is not None else None
    if isinstance(stored, dict) and stored.get("measure") in FOCUS_MEASURES:
        try:
            return PatternSource.model_validate(stored)
        except ValueError:
            logger.debug("Unreadable pattern source on review %s", row.id if row else None)
    return DEFAULT_SOURCE


def _blocks_between(
    facts: FocusFacts, tz: ZoneInfo, first: date, last: date
) -> list[FocusBlockFact]:
    return [
        block
        for block in facts.blocks
        if block.counts and first <= _local_day(block.start, tz) <= last
    ]


async def _count(
    db: AsyncSession,
    user_id: str,
    source: PatternSource,
    facts: FocusFacts | None,
    tz: ZoneInfo,
    first: date,
    last: date,
) -> FocusCount:
    """One side of a comparison over local days ``first``..``last``."""
    days = max(0, (last - first).days + 1)
    if days == 0:
        return FocusCount(days=0, of=0 if source.measure != "in_focus_distraction" else None)
    if source.measure == "clean_blocks":
        assert facts is not None
        blocks = [
            block
            for block in _blocks_between(facts, tz, first, last)
            if source.subject is None or _slot(block.start.astimezone(tz).hour) == source.subject
        ]
        clean = sum(1 for block in blocks if not block.opens)
        return FocusCount(count=clean, of=len(blocks), days=days)
    if source.measure == "app_breaks":
        assert facts is not None
        blocks = _blocks_between(facts, tz, first, last)
        broke = sum(1 for block in blocks if _breaker(block) == source.subject)
        return FocusCount(count=broke, of=len(blocks), days=days)
    if source.measure == "theme_answers":
        start, _ = local_day_window_utc(tz, first)
        _, end = local_day_window_utc(tz, last)
        rows = (
            await db.execute(
                select(FocusPause.theme).where(
                    FocusPause.user_id == user_id,
                    FocusPause.outcome == "answered",
                    FocusPause.occurred_at >= start,
                    FocusPause.occurred_at < end,
                )
            )
        ).all()
        wanted = " ".join((source.subject or "").split()).casefold()
        in_theme = sum(
            1 for (theme,) in rows if theme and " ".join(theme.split()).casefold() == wanted
        )
        return FocusCount(count=in_theme, of=len(rows), days=days)
    if source.measure == "done_rate":
        planned = done = 0
        for offset in range(days):
            for item in await day_items_service.list_day_items(
                db, user_id, first + timedelta(days=offset)
            ):
                planned += 1
                done += item.status == "done"
        return FocusCount(count=done, of=planned, days=days)
    # in_focus_distraction: opens that started inside focus, and their minutes there.
    assert facts is not None
    sessions = [
        session for session in facts.sessions if first <= _local_day(session.start, tz) <= last
    ]
    opens = sum(1 for session in sessions if session.distracting_open)
    seconds = sum(session.in_focus_seconds for session in sessions)
    return FocusCount(count=opens, minutes=int(round(seconds / 60)), days=days)


async def compare(
    db: AsyncSession,
    user_id: str,
    source: PatternSource,
    before: tuple[date, date],
    since: tuple[date, date],
    *,
    now: datetime | None = None,
) -> tuple[FocusCount, FocusCount]:
    """Before and since as counts over the source's measure (one facts load for both)."""
    tz = await user_tz(db, user_id)
    facts: FocusFacts | None = None
    if source.measure in {"clean_blocks", "app_breaks", "in_focus_distraction"}:
        first = min(before[0], since[0])
        last = max(before[1], since[1])
        facts = await load_focus_facts(db, user_id, first, last, now=now)
    return (
        await _count(db, user_id, source, facts, tz, *before),
        await _count(db, user_id, source, facts, tz, *since),
    )


def _side(count: FocusCount) -> str:
    return f"{count.count} of {count.of or 0}"


def comparison_statement(source: PatternSource, before: FocusCount, since: FocusCount) -> str:
    """One line of counts, e.g. "afternoon blocks clean: 1 of 6 before, 2 of 3 since"."""
    subject = source.subject
    if source.measure == "clean_blocks":
        what = f"{subject} blocks clean" if subject else "focus blocks clean"
        return f"{what}: {_side(before)} before, {_side(since)} since"
    if source.measure == "app_breaks":
        return f"blocks {subject} broke: {_side(before)} before, {_side(since)} since"
    if source.measure == "theme_answers":
        return f"answers saying “{subject}”: {_side(before)} before, {_side(since)} since"
    if source.measure == "done_rate":
        return f"items done: {_side(before)} before, {_side(since)} since"

    def opens(count: FocusCount) -> str:
        day_word = "day" if count.days == 1 else "days"
        return f"{count.count} ({count.minutes or 0} min) in {count.days} {day_word}"

    return f"opens during focus: {opens(before)} before, {opens(since)} since"


def held(source: PatternSource, before: FocusCount, since: FocusCount) -> bool:
    """True when the measure improved from before to since (counts, never a score)."""
    if source.measure == "in_focus_distraction":
        if before.days == 0 or since.days == 0:
            return False
        opens_before = _per_day(before.count, before.days)
        opens_since = _per_day(since.count, since.days)
        minutes_before = _per_day(before.minutes, before.days)
        minutes_since = _per_day(since.minutes, since.days)
        return opens_since < opens_before and minutes_since <= minutes_before
    ratio_before, ratio_since = _ratio(before), _ratio(since)
    if ratio_before is None or ratio_since is None:
        return False
    if source.measure in {"clean_blocks", "done_rate"}:
        return ratio_since > ratio_before
    return ratio_since < ratio_before  # app_breaks, theme_answers: fewer is better


async def focus_change(
    db: AsyncSession, user_id: str, today: date, *, now: datetime | None = None
) -> FocusChangeOut:
    """``GET /focus/change``: this week's change with before-vs-since counts (AC4)."""
    monday = week_span(today)[0]
    reviewed = monday - timedelta(days=7)
    contract = await _contract(db, user_id, reviewed)
    if contract is None:
        return FocusChangeOut(week_start=monday)
    source = await change_source(db, user_id, reviewed)
    before, since = await compare(
        db,
        user_id,
        source,
        (reviewed, reviewed + timedelta(days=6)),
        (monday, today),
        now=now,
    )
    return FocusChangeOut(
        week_start=monday,
        change=FocusChangeContract(
            behaviour=contract.behaviour,
            anchor=contract.anchor,
            if_then=contract.if_then,
            bad_day_minimum=contract.bad_day_minimum,
        ),
        started_on=monday,
        source=source,
        before=before,
        since=since,
        statement=comparison_statement(source, before, since),
    )


# --- the lesson offer -------------------------------------------------------------


def lesson_text(behaviour: str) -> str:
    """The lesson saved from a change that held; it names focus so the page lists it."""
    text = " ".join(f"For focus, this works: {behaviour.strip().rstrip('.')}.".split())
    return text[:500]


async def _lesson_saved(db: AsyncSession, user_id: str, text: str) -> bool:
    rows = (
        await db.execute(
            select(Memory.text).where(
                Memory.user_id == user_id,
                Memory.kind == "lesson",
                Memory.status == "active",
            )
        )
    ).all()
    wanted = " ".join(text.split()).casefold()
    return any(" ".join((row or "").split()).casefold() == wanted for (row,) in rows)


async def lesson_offer(
    db: AsyncSession,
    user_id: str,
    week_start: date,
    today: date,
    *,
    now: datetime | None = None,
) -> LessonOfferOut | None:
    """On the review of ``week_start``: "Keep it as a lesson" when that week's change held.

    The change that ran during the reviewed week is the contract of the week before
    it. "Before" is that earlier week, "since" the reviewed week up to today; it
    must cover ``LESSON_MIN_DAYS``. Once the lesson is saved the offer goes away.
    """
    reviewed = week_start - timedelta(days=7)
    contract = await _contract(db, user_id, reviewed)
    if contract is None:
        return None
    since_last = min(week_start + timedelta(days=6), today)
    if (since_last - week_start).days + 1 < LESSON_MIN_DAYS:
        return None
    source = await change_source(db, user_id, reviewed)
    before, since = await compare(
        db,
        user_id,
        source,
        (reviewed, week_start - timedelta(days=1)),
        (week_start, since_last),
        now=now,
    )
    if not held(source, before, since):
        return None
    text = lesson_text(contract.behaviour)
    if await _lesson_saved(db, user_id, text):
        return None
    return LessonOfferOut(text=text, quote=comparison_statement(source, before, since))


async def keep_lesson(
    db: AsyncSession,
    user_id: str,
    week_start: date,
    today: date,
    *,
    now: datetime | None = None,
) -> Memory:
    """Save the review's lesson offer as a Planning lesson, tied to that review (AC17).

    The offer is recomputed here, never taken from the client, and the Memory points
    back at the weekly review, so "What works for you" can say where it was saved.
    Raises ``ValueError`` when no lesson is on offer for that week.
    """
    offer = await lesson_offer(db, user_id, week_start, today, now=now)
    if offer is None:
        raise ValueError("There is no lesson on offer for that week.")
    review = await _review_row(db, user_id, week_start)
    if review is None:
        raise ValueError("There is no weekly review for that week.")
    return await remember(
        db,
        user_id,
        {"text": offer.text, "kind": "lesson", "domain": "planning", "source_quote": offer.quote},
        source_ref=("coach_weekly_review", str(review.id)),
    )


__all__ = [
    "BREAKER_MIN_BREAKS",
    "BREAKER_SAMPLE",
    "DEFAULT_SOURCE",
    "HISTORY_DAYS",
    "LESSON_MIN_DAYS",
    "MIN_HISTORY_DAYS",
    "THEME_MIN_COUNT",
    "TIMING_MIN_GAP",
    "TIMING_MIN_PER_SLOT",
    "FocusDetection",
    "accept_focus_next",
    "carry_into_review",
    "change_source",
    "compare",
    "comparison_statement",
    "default_review_week",
    "detect_focus_patterns",
    "find_pattern",
    "focus_change",
    "focus_next",
    "focus_pattern_read",
    "held",
    "keep_lesson",
    "lesson_offer",
    "lesson_text",
    "pattern_dict",
    "refresh_pattern",
    "select_focus_pattern",
    "theme_pattern",
]
