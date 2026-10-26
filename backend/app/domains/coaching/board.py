"""The deterministic board observe read (#222).

The board is a surface the user opened, so it may carry one grounded
observation, one ambient line, a small set of destination-scoped suggestions
and one learning card. No model call happens here: every line is a template over
facts from the tasks domain (the whiteboard read and the stale rule), and the
only write is the coaching signal state for the observation the framework
selected.

Gating (the server owns it, the client invents nothing):

- the observation and the learning card are available at every push level;
- the ambient line and the suggestions need ``Initiation.BOARD`` (levels 3–5);
- the learning card additionally needs ``journal`` consent.

Suggestions are grouped by where an accept puts the card — TODAY or THIS WEEK —
plus a Discuss-only group for parked cards. A suggestion always names a real
card and the client turns it into one board gesture on that card; the coach
never creates a task.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.coaching.context import CoachContext, coach_context
from app.domains.coaching.delivery import DeliveryTier, compute_delivery
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SIGNAL_READS
from app.domains.coaching.service import (
    _collect_candidates,
    _is_eligible,
    _load_states,
    _resolve_now,
    _sort_key,
    _state_key,
    record_signal_outcome,
    record_signal_raised,
)
from app.domains.coaching.signals import PRIORITY_PATTERN, Signal
from app.domains.coaching.task_stale import StaleTask, stale_tasks
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.push import Initiation
from app.domains.settings.service import may_initiate, may_read
from app.domains.tasks import service as tasks_service
from app.domains.tasks.schemas import BoardCard, WhiteboardRead
from app.domains.tasks.whiteboard import THIS_WEEK_DAYS, read_whiteboard

BOARD_OBSERVE_TRIGGERS: tuple[str, ...] = (
    "opened",
    "card_added",
    "first_cross_off",
    "stale_pulled",
    "overcommitted",
    # A write the margin reflects landed (a task edit/status move from the card
    # detail, or a learning edit/archive); the client re-reads the new board.
    "board_changed",
)

OVERCOMMITTED_CARDS = 5
OVERCOMMITTED_MINUTES = 6 * 60
QUICK_WIN_MINUTES = 30
#: Each section stays short; the margin is a quiet column, not a queue.
SECTION_CAP = 2

SuggestionKind = Literal["carried", "due_today", "quick_win", "due_this_week", "stale"]
SuggestionSection = Literal["today", "this_week", "worth_a_look"]

#: One destination per kind, so a suggestion can never claim the wrong heading.
KIND_SECTIONS: dict[SuggestionKind, SuggestionSection] = {
    "carried": "today",
    "due_today": "today",
    "quick_win": "today",
    "due_this_week": "this_week",
    "stale": "worth_a_look",
}

SECTION_ORDER: tuple[SuggestionSection, ...] = ("today", "this_week", "worth_a_look")

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class BoardObservation:
    signal_id: str
    statement: str
    question: str
    sample_size: int
    provenance: str
    #: Internal only: the structured ref behind ``provenance``, used to ground
    #: the ambient line and suggestions. Never serialized to the client.
    kind: str = ""
    ref_type: str | None = None
    ref_id: str | None = None
    #: The one ref the client sees: when the observation is about a card, the
    #: margin uses it to avoid repeating that card as a suggestion below the
    #: note (the sticky observation can outlive the read that composed it).
    subject_task_id: str | None = None


@dataclass(frozen=True)
class BoardSuggestion:
    """One destination-scoped proposal over an existing board card.

    ``section`` is the heading the margin shows. ``on_date`` is the day an
    ``Add to this week`` accept schedules the card for; it is null for every
    other kind, whose destination needs no extra date.
    """

    id: str
    title: str
    reason: str
    kind: SuggestionKind
    section: SuggestionSection
    #: The real task title the suggestion talks about.
    task_title: str
    task_id: str
    on_date: date | None = None


@dataclass(frozen=True)
class BoardLearningCard:
    learning_id: str
    title: str
    lesson: str
    evidence_count: int
    source_date: date


@dataclass(frozen=True)
class BoardCoachRead:
    observation: BoardObservation | None = None
    ambient_line: str | None = None
    suggestions: list[BoardSuggestion] = field(default_factory=list)
    learning_card: BoardLearningCard | None = None
    more: bool = False


def _board_tier(signal: Signal, state: CoachingSignalState | None) -> DeliveryTier:
    return compute_delivery(signal, state).tier


async def _select_board_signal(ctx: CoachContext) -> tuple[Signal | None, bool]:
    """One digest/quiet-tier observation and whether a second one is waiting.

    Reuses the framework's candidate collection and eligibility rules (so
    sample-size minimums, cooldown and two-ignore suppression are the same as
    every other surface) and keeps only signals whose computed tier is digest or
    quiet — instant-tier kinds stay in the bell.
    """
    candidates = await _collect_candidates(ctx, SIGNAL_READS)
    now_utc = await _resolve_now(ctx.db, ctx.user_id, None)
    states = await _load_states(ctx.db, ctx.user_id)
    eligible = [
        signal
        for signal in candidates
        if _is_eligible(signal, states.get(_state_key(signal)), now_utc)
        and _board_tier(signal, states.get(_state_key(signal)))
        in (DeliveryTier.DIGEST, DeliveryTier.QUIET)
    ]
    eligible.sort(key=_sort_key)
    if not eligible:
        return None, False
    return eligible[0], len(eligible) > 1


async def _provenance(db: AsyncSession, user_id: str, signal: Signal) -> str:
    """A short, human-readable source for the observation card.

    A task-backed signal names the card itself ("Board · Reorganise the
    bookshelf"); anything ref-less or unreadable falls back to "Your board".
    """
    if signal.ref_type == "task" and signal.ref_id:
        task = await tasks_service.get_task(db, user_id, signal.ref_id)
        if task is not None:
            return f"Board · {task.title}"
    return "Your board"


async def _learning_card(db: AsyncSession, user_id: str) -> BoardLearningCard | None:
    """The active learning with the most recent evidence, or None.

    Journal consent gates the card; zero evidence means no card, never a
    fabricated one. Nothing is written.
    """
    if not await may_read(db, user_id, ConsentFamily.JOURNAL):
        return None
    recent = (
        await db.execute(
            select(LearningEvidence, Learning)
            .join(Learning, Learning.id == LearningEvidence.learning_id)
            .where(Learning.user_id == user_id, Learning.status == "active")
            .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
            .limit(1)
        )
    ).first()
    if recent is None:
        return None
    evidence, learning = recent
    count = await db.scalar(
        select(func.count(LearningEvidence.id)).where(LearningEvidence.learning_id == learning.id)
    )
    return BoardLearningCard(
        learning_id=learning.id,
        title=learning.title,
        lesson=learning.lesson,
        evidence_count=int(count or 0),
        source_date=evidence.occurred_on,
    )


def _days_label(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"


def _calendar_label(day: date) -> str:
    return f"{_WEEKDAYS[day.weekday()][:3]} {day.day} {_MONTHS[day.month - 1]}"


def _due_reason(day: date, due: date) -> str:
    """One plain line for a deadline, never shaming the user."""
    delta = (due - day).days
    if delta == 0:
        return "due today"
    if delta < 0:
        days = abs(delta)
        return "due 1 day ago" if days == 1 else f"due {days} days ago"
    return f"due {_calendar_label(due)}"


def _duration_label(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    if not rest:
        return f"{hours} h"
    return f"{hours} h {rest} min"


def _ambient_line(today_cards: Sequence[BoardCard]) -> str | None:
    """The day-shape line, and only that: it never repeats a suggestion card."""
    minutes = sum(card.estimated_minutes or 30 for card in today_cards)
    if len(today_cards) >= OVERCOMMITTED_CARDS or minutes > OVERCOMMITTED_MINUTES:
        return (
            f"{len(today_cards)} cards today and about {_duration_label(minutes)} of work "
            "— more than a day holds?"
        )
    return None


def _suggestion(
    *,
    kind: SuggestionKind,
    task_id: str,
    task_title: str,
    title: str,
    reason: str,
    on_date: date | None = None,
) -> BoardSuggestion:
    return BoardSuggestion(
        id=f"{kind}:{task_id}",
        title=title,
        reason=reason,
        kind=kind,
        section=KIND_SECTIONS[kind],
        task_title=task_title,
        task_id=task_id,
        on_date=on_date,
    )


def _build_suggestions(
    day: date,
    board: WhiteboardRead,
    observation: BoardObservation | None,
    stale: Sequence[StaleTask],
) -> list[BoardSuggestion]:
    """Every section in display order, capped per section, one card per task.

    The rules, all in the user's local day: a deadline wins over a quick win, a
    carried card stays in TODAY, and a card the observation already names is
    never repeated as a suggestion.
    """
    observation_task_id = (
        observation.ref_id if observation is not None and observation.ref_type == "task" else None
    )
    # The note already names this card; no section may repeat it.
    used: set[str] = {observation_task_id} if observation_task_id else set()
    week_end = day + timedelta(days=THIS_WEEK_DAYS)

    today: list[BoardSuggestion] = []
    carried = next(
        (card for card in board.zones.today if card.carried_days > 0 and card.task_id not in used),
        None,
    )
    if carried is not None:
        today.append(
            _suggestion(
                kind="carried",
                task_id=carried.task_id,
                task_title=carried.title,
                title=f"Keep '{carried.title}' on today",
                reason=f"carried {_days_label(carried.carried_days)}",
            )
        )
        used.add(carried.task_id)

    due_cards = sorted(
        (
            (card, card.due_date)
            for card in board.zones.someday
            if card.due_date is not None and card.due_date <= day and card.task_id not in used
        ),
        key=lambda pair: pair[1],
    )
    for card, due in due_cards:
        if due < day:
            title = f"'{card.title}' is due — put it on today?"
        else:
            title = f"'{card.title}' is due today — put it on today?"
        today.append(
            _suggestion(
                kind="due_today",
                task_id=card.task_id,
                task_title=card.title,
                title=title,
                reason=_due_reason(day, due),
            )
        )
        used.add(card.task_id)

    quick_win = next(
        (
            card
            for card in board.zones.someday
            if card.task_id not in used
            and card.estimated_minutes is not None
            and 0 < card.estimated_minutes <= QUICK_WIN_MINUTES
            # A deadline inside the week owns the card; it is offered there.
            and (card.due_date is None or card.due_date > week_end)
        ),
        None,
    )
    if quick_win is not None:
        minutes = quick_win.estimated_minutes
        today.append(
            _suggestion(
                kind="quick_win",
                task_id=quick_win.task_id,
                task_title=quick_win.title,
                title=f"Knock out '{quick_win.title}' ({minutes} min)",
                reason=f"quick win · {minutes} min",
            )
        )
        used.add(quick_win.task_id)

    this_week: list[BoardSuggestion] = []
    week_cards = sorted(
        (
            (card, card.due_date)
            for card in board.zones.someday
            if card.due_date is not None
            and day + timedelta(days=1) < card.due_date <= week_end
            and card.task_id not in used
        ),
        key=lambda pair: pair[1],
    )
    for card, due in week_cards:
        this_week.append(
            _suggestion(
                kind="due_this_week",
                task_id=card.task_id,
                task_title=card.title,
                title=f"'{card.title}' is due {_WEEKDAYS[due.weekday()]} — give it a day",
                reason=_due_reason(day, due),
                on_date=due,
            )
        )
        used.add(card.task_id)

    worth: list[BoardSuggestion] = []
    for item in stale:
        task = item.task
        # SOMEDAY only: a carried card is a TODAY card.
        if task.scheduled_date is not None:
            continue
        if task.id in used:  # includes the card the observation already names
            continue
        moves = task.deferred_count
        if item.trigger == "parked":
            reason = f"parked {_days_label(item.parked_days)}"
            if moves > 0:
                reason += f" · moved {moves}×"
        else:
            reason = f"moved {moves}×"
        worth.append(
            _suggestion(
                kind="stale",
                task_id=task.id,
                task_title=task.title,
                title=f"Decide on '{task.title}' — keep it or let it go",
                reason=reason,
            )
        )
        used.add(task.id)

    sections: dict[SuggestionSection, list[BoardSuggestion]] = {
        "today": today,
        "this_week": this_week,
        "worth_a_look": worth,
    }
    return [
        suggestion for section in SECTION_ORDER for suggestion in sections[section][:SECTION_CAP]
    ]


async def observe_board(
    db: AsyncSession,
    user_id: str,
    *,
    day: date | None = None,
    trigger: str = "opened",
) -> BoardCoachRead:
    """Compose the board's one observation, one line, sectioned proposals and a card.

    ``trigger`` is the client's user action (open / gesture); the server owns
    cooldowns, so the trigger never changes what is true, only when the client
    asks. Only ``CoachingSignalState`` rows may be written.
    """
    if trigger not in BOARD_OBSERVE_TRIGGERS:
        raise ValueError(f"Unknown board trigger: {trigger!r}")
    ctx = await coach_context(db, user_id, today=day)

    selected, more = await _select_board_signal(ctx)
    observation: BoardObservation | None = None
    if selected is not None:
        await record_signal_raised(db, user_id, selected)
        observation = BoardObservation(
            signal_id=selected.id,
            statement=selected.statement,
            question=selected.question,
            sample_size=selected.sample_size,
            provenance=await _provenance(db, user_id, selected),
            kind=selected.kind,
            ref_type=selected.ref_type,
            ref_id=selected.ref_id,
            subject_task_id=selected.ref_id if selected.ref_type == "task" else None,
        )

    ambient_line: str | None = None
    suggestions: list[BoardSuggestion] = []
    if await may_initiate(db, user_id, Initiation.BOARD):
        # The coach's offers must not change with the drawer's My/Coach mode, so
        # the suggestion read always uses the deterministic Coach order.
        board = await read_whiteboard(db, ctx.user_id, day=ctx.today, order="coach")
        ambient_line = _ambient_line(board.zones.today)
        suggestions = _build_suggestions(ctx.today, board, observation, await stale_tasks(ctx))

    return BoardCoachRead(
        observation=observation,
        ambient_line=ambient_line,
        suggestions=suggestions,
        learning_card=await _learning_card(db, user_id),
        more=more,
    )


def _parse_signal_id(signal_id: str) -> tuple[str, str, str]:
    parts = signal_id.split(":")
    if len(parts) != 3 or not parts[0]:
        raise ValueError(f"Invalid signal id: {signal_id!r}")
    return parts[0], parts[1], parts[2]


async def dismiss_board_signal(db: AsyncSession, user_id: str, signal_id: str) -> None:
    """Record ``ignored`` for one raised observation (two ignores suppress it)."""
    kind, ref_type, ref_id = _parse_signal_id(signal_id)
    state = await db.scalar(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == kind,
            CoachingSignalState.ref_type == ref_type,
            CoachingSignalState.ref_id == ref_id,
        )
    )
    if state is None:
        raise LookupError(f"Signal not found: {signal_id}")
    signal = Signal(
        kind=kind,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=1,
        minimum=1,
        statement="",
        question="",
        cooldown=timedelta(0),
        ref_type=ref_type or None,
        ref_id=ref_id or None,
    )
    await record_signal_outcome(db, user_id, signal, "ignored")


__all__ = [
    "BOARD_OBSERVE_TRIGGERS",
    "BoardCoachRead",
    "BoardLearningCard",
    "BoardObservation",
    "BoardSuggestion",
    "SuggestionKind",
    "SuggestionSection",
    "dismiss_board_signal",
    "observe_board",
]
