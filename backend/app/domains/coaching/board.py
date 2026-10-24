"""The deterministic board observe read (#222).

The board is a surface the user opened, so it may carry one grounded
observation, one ambient line, up to two proposals and one learning card. No
model call happens here: every line is a template over facts from the tasks
domain (the whiteboard read), and the only write is the coaching signal state
for the observation the framework selected.

Gating (the server owns it, the client invents nothing):

- the observation and the learning card are available at every push level;
- the ambient line and the suggestions need ``Initiation.BOARD`` (levels 3–5);
- the learning card additionally needs ``journal`` consent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local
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
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.push import Initiation
from app.domains.settings.service import may_initiate, may_read
from app.domains.tasks import service as tasks_service
from app.domains.tasks.whiteboard import read_whiteboard

BOARD_OBSERVE_TRIGGERS: tuple[str, ...] = (
    "opened",
    "card_added",
    "first_cross_off",
    "stale_pulled",
    "overcommitted",
)

OVERCOMMITTED_CARDS = 5
OVERCOMMITTED_MINUTES = 6 * 60
QUICK_WIN_MINUTES = 30

SuggestionKind = Literal["carried", "quick_win", "stale", "overcommitted"]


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


@dataclass(frozen=True)
class BoardSuggestion:
    id: str
    title: str
    reason: str
    kind: SuggestionKind = "overcommitted"
    #: The real task title the suggestion talks about; null for the day-shape
    #: suggestion, which names no single card.
    task_title: str | None = None
    task_id: str | None = None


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


def _ambient_line(fact: tuple[str, Any, Any]) -> str:
    kind, first, second = fact
    if kind == "carried":
        return f"'{first.title}' has been carried {_days_label(first.carried_days)} — still today?"
    if kind == "quick_win":
        return f"'{first.title}' is a quick {first.estimated_minutes}-minute win if you have a gap."
    if kind == "overcommitted":
        return f"{first} cards today and about {second} minutes of work — more than a day holds?"
    if kind == "stale":
        _, parked_days, moves = second
        return f"'{first}' has been parked {_days_label(parked_days)} — still worth keeping?"
    return str(first)


def _stale_reason(parked_days: int, moves: int) -> str:
    reason = f"parked {_days_label(parked_days)}"
    if moves > 0:
        reason += f" · moved {moves}×"
    return reason


def _suggestion(fact: tuple[str, Any, Any]) -> BoardSuggestion:
    kind, first, second = fact
    if kind == "carried":
        return BoardSuggestion(
            id=f"carried:{first.task_id}",
            title=f"Decide whether '{first.title}' still belongs today",
            reason=f"carried {_days_label(first.carried_days)}",
            kind="carried",
            task_title=first.title,
            task_id=first.task_id,
        )
    if kind == "quick_win":
        return BoardSuggestion(
            id=f"quick_win:{first.task_id}",
            title=f"Knock out '{first.title}' ({first.estimated_minutes} min)",
            reason=f"quick win · {first.estimated_minutes} min",
            kind="quick_win",
            task_title=first.title,
            task_id=first.task_id,
        )
    if kind == "stale":
        task_id, parked_days, moves = second
        return BoardSuggestion(
            id=f"stale:{task_id}",
            title=f"Decide on '{first}' — keep it or let it go",
            reason=_stale_reason(parked_days, moves),
            kind="stale",
            task_title=first,
            task_id=task_id,
        )
    return BoardSuggestion(
        id="overcommitted:today",
        title="Pick the three things today actually needs",
        reason=f"{first} cards · about {second} min",
        kind="overcommitted",
        task_title=None,
    )


async def _facts(
    db: AsyncSession, ctx: CoachContext, observation: BoardObservation | None
) -> list[tuple[str, Any, Any]]:
    """Grounded facts in a fixed precedence: carried, quick win, shape, stale.

    No calendar or health read happens here; the shape uses only the board's own
    open count and minute estimates.
    """
    board = await read_whiteboard(db, ctx.user_id, day=ctx.today)
    facts: list[tuple[str, Any, Any]] = []
    carried = next((card for card in board.zones.today if card.carried_days > 0), None)
    if carried is not None:
        facts.append(("carried", carried, None))
    quick_win = None
    for card in board.zones.someday:
        minutes = card.estimated_minutes
        if minutes is not None and 0 < minutes <= QUICK_WIN_MINUTES:
            quick_win = card
            break
    if quick_win is not None:
        facts.append(("quick_win", quick_win, None))
    today = board.zones.today
    minutes = sum(card.estimated_minutes or 30 for card in today)
    if len(today) >= OVERCOMMITTED_CARDS or minutes > OVERCOMMITTED_MINUTES:
        facts.append(("overcommitted", len(today), minutes))
    if observation is not None and observation.kind == "task_stale":
        ref_id = observation.ref_id
        if ref_id:
            task = await tasks_service.get_task(db, ctx.user_id, ref_id)
            if task is not None:
                parked_days = 0
                if task.created_at is not None:
                    parked_days = max(
                        0, (ctx.today - to_local(task.created_at, ctx.tz).date()).days
                    )
                facts.append(("stale", task.title, (task.id, parked_days, task.deferred_count)))
    return facts


async def observe_board(
    db: AsyncSession,
    user_id: str,
    *,
    day: date | None = None,
    trigger: str = "opened",
) -> BoardCoachRead:
    """Compose the board's one observation, one line, two proposals and a card.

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
        )

    ambient_line: str | None = None
    suggestions: list[BoardSuggestion] = []
    if await may_initiate(db, user_id, Initiation.BOARD):
        facts = await _facts(db, ctx, observation)
        if facts:
            ambient_line = _ambient_line(facts[0])
            suggestions = [_suggestion(fact) for fact in facts[:2]]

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
    "SuggestionKind",
    "BoardCoachRead",
    "BoardLearningCard",
    "BoardObservation",
    "BoardSuggestion",
    "dismiss_board_signal",
    "observe_board",
]
