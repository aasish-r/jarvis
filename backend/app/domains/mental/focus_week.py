"""The Focus page's read model (#557): one week or month of focus.

``get_focus_week`` answers ``GET /api/mental/focus-week`` and ``accept_target``
answers ``POST /api/mental/target/accept``, behind the shapes in ``schemas.py``.

- **Distraction** is tracked-app use inside a focus block (planned window or
  in-progress session). Use outside every block is reported separately as neutral
  minutes and opens; nothing here ever calls it distraction.
- Every ``previous`` is the previous period over the *same days* (Mon–Thu against
  Mon–Thu while a week is running; day 1–N against day 1–N for a month).
- The whole read is a fixed number of queries (blocks, events, memories, lesson
  provenance, pauses): a month costs the same as a week.
- The "why" themes and pause counts come from ``pause.theme_summary`` (T3); until
  it lands the card reads as empty.

Mental never reads coaching: this week's change and the "Next to try" pattern are
coaching's endpoints (``/api/coaching/focus/*``), which read mental instead.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local, user_tz
from app.domains.memory.models import Memory
from app.domains.memory.service import list_memories, update_memory
from app.domains.mental import pause
from app.domains.mental.reality_overlay import FocusBlockFact, FocusFacts, load_focus_facts
from app.domains.mental.schemas import (
    FocusAppRow,
    FocusBestHourCell,
    FocusBestHours,
    FocusCheckIn,
    FocusFigure,
    FocusFigures,
    FocusFollowThroughFigure,
    FocusLesson,
    FocusOutsideTotals,
    FocusPeriod,
    FocusRibbonMark,
    FocusTarget,
    FocusTargetAcceptRequest,
    FocusTargetAcceptResponse,
    FocusTargetOffer,
    FocusToday,
    FocusTodayBlock,
    FocusWeekDay,
    FocusWeekResponse,
    FocusWhy,
)
from app.domains.mental.service import (
    _FOCUS_TARGET_RE,
    focus_rules,
    focus_target_on,
    parse_daily_focus_target,
)
from app.domains.planner.models import SessionFeedback, TimeBlock

OFFER_STEP_MINUTES = 15
OFFER_WEEKDAYS = 5
OFFER_THRESHOLD = 4
_FOCUS_WORD = re.compile(r"\bfocus", re.IGNORECASE)


def period_bounds(start: date, period: FocusPeriod) -> tuple[date, date]:
    """The period containing ``start``: its Monday–Sunday week or calendar month."""
    if period == "month":
        first = start.replace(day=1)
        next_first = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        return first, next_first - timedelta(days=1)
    monday = start - timedelta(days=start.weekday())
    return monday, monday + timedelta(days=6)


def _previous_bounds(start: date, end: date, period: FocusPeriod) -> tuple[date, date]:
    if period == "month":
        last = start - timedelta(days=1)
        return last.replace(day=1), last
    return start - timedelta(days=7), end - timedelta(days=7)


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def _minutes(seconds: float) -> int:
    return int(round(seconds / 60))


def _figure(value: float | None, previous: float | None) -> FocusFigure:
    change = None if value is None or previous is None else value - previous
    return FocusFigure(value=value, previous=previous, change=change)


def _fmt_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours}h {rest}m"
    return f"{hours}h" if hours else f"{rest}m"


class _DayTotals:
    """What one local day held, from the batched facts."""

    __slots__ = ("focused", "in_minutes", "in_opens", "out_minutes", "out_opens", "planned")

    def __init__(self) -> None:
        self.planned = 0
        self.focused = 0
        self.in_minutes = 0
        self.in_opens = 0
        self.out_minutes = 0
        self.out_opens = 0


def _day_totals(facts: FocusFacts, tz: ZoneInfo) -> dict[date, _DayTotals]:
    totals: dict[date, _DayTotals] = defaultdict(_DayTotals)
    for block in facts.blocks:
        if block.status == "cancelled":
            continue
        day = totals[to_local(block.start, tz).date()]
        # Planned counts every block still on the plan, later ones included;
        # focused and distraction only count blocks that have begun.
        day.planned += block.planned_minutes
        if not block.counts:
            continue
        day.focused += block.focused_minutes
        day.in_minutes += _minutes(block.distraction_seconds)
        day.in_opens += len(block.opens)
    outside_seconds: dict[date, int] = defaultdict(int)
    for session in facts.sessions:
        local_day = to_local(session.start, tz).date()
        outside_seconds[local_day] += session.outside_seconds
        if not session.opened_in_focus:
            totals[local_day].out_opens += 1
    for local_day, seconds in outside_seconds.items():
        totals[local_day].out_minutes = _minutes(seconds)
    return totals


def _app_rows(
    facts: FocusFacts, tz: ZoneInfo, current: tuple[date, date], previous: tuple[date, date]
) -> tuple[list[FocusAppRow], list[FocusAppRow]]:
    """Per-app tables: [in focus (distraction)], [outside focus (neutral)]."""
    # label -> [opens, seconds, previous opens, previous seconds]
    inside: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    outside: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for session in facts.sessions:
        local_day = to_local(session.start, tz).date()
        if current[0] <= local_day <= current[1]:
            offset = 0
        elif previous[0] <= local_day <= previous[1]:
            offset = 2
        else:
            continue
        if session.in_focus_seconds or session.distracting_open:
            row = inside[session.label]
            row[offset] += 1 if session.distracting_open else 0
            row[offset + 1] += session.in_focus_seconds
        if session.outside_seconds or not session.opened_in_focus:
            row = outside[session.label]
            row[offset] += 0 if session.opened_in_focus else 1
            row[offset + 1] += session.outside_seconds

    def rows(table: dict[str, list[int]]) -> list[FocusAppRow]:
        built = [
            FocusAppRow(
                label=label,
                opens=values[0],
                minutes=_minutes(values[1]),
                previous_opens=values[2],
                previous_minutes=_minutes(values[3]),
            )
            for label, values in table.items()
        ]
        built = [
            row
            for row in built
            if row.opens or row.minutes or row.previous_opens or row.previous_minutes
        ]
        return sorted(built, key=lambda row: (-row.minutes, -row.opens, row.label))

    return rows(inside), rows(outside)


def _best_hours(facts: FocusFacts, tz: ZoneInfo, first: date, last: date) -> FocusBestHours:
    """Focused seconds by weekday × local hour: block time minus its in-block slips."""
    cells: dict[tuple[int, int], float] = defaultdict(float)
    for block in facts.blocks:
        if not block.counts or not (first <= to_local(block.start, tz).date() <= last):
            continue
        cursor = block.start
        while cursor < block.end:
            local = to_local(cursor, tz)
            boundary = (
                local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            ).astimezone(UTC)
            piece_end = min(block.end, boundary)
            seconds = (piece_end - cursor).total_seconds()
            for session, _ in block.slips:
                lo, hi = max(cursor, session.start), min(piece_end, session.end)
                seconds -= max(0.0, (hi - lo).total_seconds())
            cells[(local.weekday(), local.hour)] += max(0.0, seconds)
            cursor = piece_end
    listed = [
        FocusBestHourCell(weekday=weekday, hour=hour, focused_min=_minutes(seconds))
        for (weekday, hour), seconds in sorted(cells.items())
        if _minutes(seconds) > 0
    ]
    return FocusBestHours(cells=listed, max_minutes=max((c.focused_min for c in listed), default=0))


def _today_detail(facts: FocusFacts, tz: ZoneInfo, today: date) -> FocusToday:
    blocks: list[FocusTodayBlock] = []
    for block in facts.blocks:
        if to_local(block.start, tz).date() != today:
            continue
        breaker = None
        first_slip = None
        if block.counts and block.opens:
            seconds_by_label: dict[str, int] = defaultdict(int)
            for session, seconds in block.slips:
                seconds_by_label[session.label] += seconds
            breaker = max(
                seconds_by_label or {block.opens[0].label: 0},
                key=lambda label: seconds_by_label.get(label, 0),
            )
            first_slip = int((block.opens[0].start - block.start).total_seconds() // 60)
        has_check_in = any(
            value is not None for value in (block.focus_rating, block.work_rating, block.note)
        )
        blocks.append(
            FocusTodayBlock(
                id=block.id,
                start_time=to_local(block.start, tz).strftime("%H:%M"),
                end_time=to_local(block.end, tz).strftime("%H:%M"),
                title=block.title,
                status=block.status,  # type: ignore[arg-type]
                planned_minutes=block.planned_minutes,
                focused_minutes=block.focused_minutes,
                opens=len(block.opens) if block.counts else 0,
                breaker_app=breaker,
                first_slip_minute=first_slip,
                check_in=FocusCheckIn(
                    focus_rating=block.focus_rating,
                    work_rating=block.work_rating,
                    note=block.note,
                )
                if has_check_in
                else None,
            )
        )
    marks: list[FocusRibbonMark] = []
    for session in facts.sessions:
        local = to_local(session.start, tz)
        if local.date() != today:
            continue
        marks.append(
            FocusRibbonMark(
                minute=local.hour * 60 + local.minute,
                label=session.label,
                minutes=_minutes((session.end - session.start).total_seconds()),
                in_focus=session.distracting_open,
            )
        )
    return FocusToday(date=today, blocks=blocks, marks=marks)


# --- Target offer (AC14) -----------------------------------------------------------


def _offer(
    rules: list[tuple[Memory, int]], totals: dict[date, _DayTotals], today: date, tz: ZoneInfo
) -> tuple[Memory | None, int | None, FocusTargetOffer | None]:
    """The rule behind the target, its minutes, and a raise or step-down when earned.

    Looks at the last five weekdays *before* today (today is not over): hit on 4 of
    them raises by 15 minutes, missed on 4 steps down by 15. Nothing else offers.
    Only days after the rule was last set count, so an accepted raise is earned
    afresh rather than judged against days that ran under the old target.
    """
    if not rules:
        return None, None, None
    rule, target = max(rules, key=lambda pair: pair[1])
    set_on = to_local(rule.updated_at, tz).date() if rule.updated_at else None
    weekdays: list[date] = []
    cursor = today - timedelta(days=1)
    while len(weekdays) < OFFER_WEEKDAYS:
        if cursor.weekday() < 5:
            weekdays.append(cursor)
        cursor -= timedelta(days=1)
    hits = misses = 0
    for day in weekdays:
        if not _applies(rule, day) or (set_on is not None and day <= set_on):
            continue
        focused = totals[day].focused if day in totals else 0
        if focused >= target:
            hits += 1
        else:
            misses += 1
    if hits >= OFFER_THRESHOLD and target + OFFER_STEP_MINUTES <= 24 * 60:
        return (
            rule,
            target,
            FocusTargetOffer(
                direction="raise",
                from_minutes=target,
                to_minutes=target + OFFER_STEP_MINUTES,
                count=hits,
                of_days=OFFER_WEEKDAYS,
                statement=f"You hit {_fmt_minutes(target)} on {hits} of the last 5 weekdays.",
            ),
        )
    if misses >= OFFER_THRESHOLD and target - OFFER_STEP_MINUTES > 0:
        return (
            rule,
            target,
            FocusTargetOffer(
                direction="step_down",
                from_minutes=target,
                to_minutes=target - OFFER_STEP_MINUTES,
                count=misses,
                of_days=OFFER_WEEKDAYS,
                statement=f"You missed {_fmt_minutes(target)} on {misses} of the last 5 weekdays.",
            ),
        )
    return rule, target, None


def _applies(rule: Memory, day: date) -> bool:
    return focus_target_on([(rule, 1)], day) is not None


def _offer_days(today: date) -> date:
    """The oldest weekday the offer looks at (so the batched read covers it)."""
    count = 0
    cursor = today - timedelta(days=1)
    while True:
        if cursor.weekday() < 5:
            count += 1
            if count == OFFER_WEEKDAYS:
                return cursor
        cursor -= timedelta(days=1)


def _now_local(tz: ZoneInfo, now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(tz)


async def _focus_lessons(
    db: AsyncSession, memories: list[Memory], tz: ZoneInfo
) -> list[FocusLesson]:
    """Planning-group lessons that mention focus or came from a focus check-in."""
    lessons = [m for m in memories if m.kind == "lesson" and m.domain == "planning"]
    feedback_ids = [
        m.source_ref_id
        for m in lessons
        if m.source_ref_type == "session_feedback" and m.source_ref_id
    ]
    focus_feedback: set[str] = set()
    if feedback_ids:
        rows = await db.execute(
            select(SessionFeedback.id)
            .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
            .where(SessionFeedback.id.in_(feedback_ids), TimeBlock.block_type == "focus")
        )
        focus_feedback = {row[0] for row in rows.all()}
    out: list[FocusLesson] = []
    for memory in sorted(lessons, key=lambda m: m.created_at, reverse=True):
        from_check_in = memory.source_ref_type == "session_feedback" and (
            memory.source_ref_id in focus_feedback
        )
        mentions = bool(_FOCUS_WORD.search(f"{memory.text} {memory.source_quote or ''}"))
        if not (from_check_in or mentions):
            continue
        ref_type = memory.source_ref_type or ""
        if from_check_in:
            saved_from = "Focus check-in"
        elif "weekly" in ref_type:
            saved_from = "Weekly review"
        elif memory.source == "journal_extracted":
            saved_from = "Journal"
        elif memory.source_message_id:
            saved_from = "Assistant"
        else:
            saved_from = None
        out.append(
            FocusLesson(
                id=memory.id,
                text=memory.text,
                quote=memory.source_quote or None,
                saved_at=memory.created_at,
                saved_from=saved_from,
            )
        )
    return out


async def get_focus_week(
    db: AsyncSession,
    user_id: str,
    start: date,
    period: FocusPeriod,
    *,
    now: datetime | None = None,
) -> FocusWeekResponse:
    """Everything the Focus page draws for the period containing ``start``.

    ``now`` is for tests; callers leave it out.
    """
    tz = await user_tz(db, user_id)
    today = _now_local(tz, now).date()
    first, last = period_bounds(start, period)
    prev_first, prev_last = _previous_bounds(first, last, period)

    # The days counted so far, and the same number of days of the previous period.
    through = min(last, today)
    counted = _days(first, through) if through >= first else []
    prev_through = min(prev_last, prev_first + timedelta(days=len(counted) - 1))
    prev_counted = _days(prev_first, prev_through) if counted else []

    facts = await load_focus_facts(
        db,
        user_id,
        min(prev_first, _offer_days(today)),
        max(last, today),
        now=now,
    )
    memories = await list_memories(db, user_id, status="active")
    rules = focus_rules(memories)
    totals = _day_totals(facts, tz)

    def total(day: date) -> _DayTotals:
        return totals[day] if day in totals else _DayTotals()

    def hit_days(days: list[date]) -> tuple[int, int]:
        with_target = [(day, focus_target_on(rules, day)) for day in days]
        with_target = [(day, target) for day, target in with_target if target is not None]
        return sum(1 for day, target in with_target if total(day).focused >= target), len(
            with_target
        )

    hit, target_days = hit_days(counted)
    prev_hit, _ = hit_days(prev_counted)

    def block_days(first_day: date, last_day: date) -> list[FocusBlockFact]:
        return [
            block
            for block in facts.blocks
            if first_day <= to_local(block.start, tz).date() <= last_day
        ]

    cur_blocks = block_days(first, through) if counted else []
    prev_blocks = block_days(prev_first, prev_through) if counted else []

    def follow(blocks: list[FocusBlockFact]) -> tuple[int, int]:
        return (
            sum(1 for block in blocks if block.status == "done"),
            sum(1 for block in blocks if block.status == "cancelled"),
        )

    def average_rating(blocks: list[FocusBlockFact]) -> float | None:
        ratings = [block.focus_rating for block in blocks if block.focus_rating is not None]
        return sum(ratings) / len(ratings) if ratings else None

    done, dropped = follow(cur_blocks)
    prev_done, prev_dropped = follow(prev_blocks)

    rule, target_minutes, offer = _offer(rules, totals, today, tz)

    figures = FocusFigures(
        focused_minutes=_figure(
            float(sum(total(d).focused for d in counted)),
            float(sum(total(d).focused for d in prev_counted)),
        ),
        target_minutes=target_minutes,
        target_days_hit=_figure(float(hit), float(prev_hit)),
        target_days=target_days,
        in_focus_opens=_figure(
            float(sum(total(d).in_opens for d in counted)),
            float(sum(total(d).in_opens for d in prev_counted)),
        ),
        follow_through=FocusFollowThroughFigure(
            done=done, dropped=dropped, previous_done=prev_done, previous_dropped=prev_dropped
        ),
        avg_focus_rating=_figure(average_rating(cur_blocks), average_rating(prev_blocks)),
    )

    days = [
        FocusWeekDay(
            day=day,
            focused_min=total(day).focused,
            planned_min=total(day).planned,
            target_min=focus_target_on(rules, day),
            in_focus_opens=total(day).in_opens,
            in_focus_minutes=total(day).in_minutes,
            outside_minutes=total(day).out_minutes,
            outside_opens=total(day).out_opens,
            future=day > today,
        )
        for day in _days(first, last)
    ]

    in_focus_apps, outside_apps = _app_rows(
        facts,
        tz,
        (first, through) if counted else (first, first - timedelta(days=1)),
        (prev_first, prev_through) if counted else (prev_first, prev_first - timedelta(days=1)),
    )
    outside_totals = FocusOutsideTotals(
        minutes=sum(total(d).out_minutes for d in counted),
        opens=sum(total(d).out_opens for d in counted),
        previous_minutes=sum(total(d).out_minutes for d in prev_counted),
        previous_opens=sum(total(d).out_opens for d in prev_counted),
    )

    try:
        why = await pause.theme_summary(db, user_id, first, last)
    except NotImplementedError:
        why = FocusWhy()

    return FocusWeekResponse(
        period=period,
        start=first,
        end=last,
        previous_start=prev_first,
        previous_end=prev_last,
        today=today,
        figures=figures,
        days=days,
        in_focus_apps=in_focus_apps,
        outside_apps=outside_apps,
        outside_totals=outside_totals,
        best_hours=_best_hours(facts, tz, first, last),
        today_detail=_today_detail(facts, tz, today),
        target=FocusTarget(
            rule_id=rule.id if rule else None,
            rule_text=rule.text if rule else None,
            minutes=target_minutes,
            offer=offer,
        ),
        lessons=await _focus_lessons(db, memories, tz),
        why=why,
    )


def _rewrite_target(text: str, minutes: int) -> str:
    """The rule text with its focus amount replaced, keeping the owner's style."""
    match = _FOCUS_TARGET_RE.search(text)
    if match is None:
        raise ValueError("The target rule no longer states a focus amount")
    unit = match["unit"]
    word = len(unit) > 1
    if unit.lower().startswith("h") and minutes % 60 == 0:
        amount = minutes // 60
        new_unit = ("hour" if amount == 1 else "hours") if word else unit
    elif unit.lower().startswith("h"):
        amount, new_unit = minutes, "minutes" if word else "m"
    else:
        amount, new_unit = minutes, unit
    separator = text[match.end("amount") : match.start("unit")]
    return (
        f"{text[: match.start('amount')]}{amount}{separator}{new_unit}{text[match.end('unit') :]}"
    )


async def accept_target(
    db: AsyncSession,
    user_id: str,
    request: FocusTargetAcceptRequest,
    *,
    now: datetime | None = None,
) -> FocusTargetAcceptResponse:
    """Edit the focus-target Memory rule to the offered minutes; only on this call.

    Raises ``ValueError`` when the request does not match the current offer.
    """
    tz = await user_tz(db, user_id)
    today = _now_local(tz, now).date()
    facts = await load_focus_facts(db, user_id, _offer_days(today), today, now=now)
    memories = await list_memories(db, user_id, status="active")
    rule, _, offer = _offer(focus_rules(memories), _day_totals(facts, tz), today, tz)
    if (
        rule is None
        or offer is None
        or offer.direction != request.direction
        or offer.to_minutes != request.to_minutes
    ):
        raise ValueError("That target change is no longer on offer")
    new_text = _rewrite_target(rule.text, request.to_minutes)
    if parse_daily_focus_target(new_text) != request.to_minutes:
        raise ValueError("The target rule could not be edited to that amount")
    updated = await update_memory(db, rule, {"text": new_text})
    return FocusTargetAcceptResponse(
        rule_id=updated.id, rule_text=updated.text, minutes=request.to_minutes
    )
