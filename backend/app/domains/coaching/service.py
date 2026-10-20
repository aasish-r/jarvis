"""Deterministic signal selection and the state writes the opener owns.

One signal per turn. ``select_signal`` reads the declared per-domain detectors,
keeps the single highest-priority signal that is due and unsuppressed, and
persists a state row for every eligible candidate so nothing is lost when more
than one is due. It never words anything, never writes a Suggestion or a
notification, and never marks a signal raised — that is a separate, explicit
write (``record_signal_raised``) owned by the opener/delivery path, so the
deterministic layer decides *what* was raised and the model never can.

Timestamps are stored naive UTC like the rest of the schema; comparisons happen
on aware UTC instants.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import now as user_now
from app.domains.coaching import reads as signal_reads
from app.domains.coaching.context import CoachContext
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SignalRead
from app.domains.coaching.signals import (
    SIGNAL_OUTCOMES,
    TWO_IGNORES_SUPPRESSION,
    Signal,
)

logger = logging.getLogger(__name__)

StateKey = tuple[str, str, str]


def _as_utc(value: datetime) -> datetime:
    """Normalise a stored (naive-UTC) or aware datetime to an aware UTC instant."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _resolve_now(db: AsyncSession, user_id: str, now: datetime | None) -> datetime:
    """Return the comparison instant: the injected one, else the user-local clock."""
    instant = now if now is not None else await user_now(db, user_id)
    return _as_utc(instant)


def _state_key(signal: Signal) -> StateKey:
    return (signal.kind, signal.ref_type or "", signal.ref_id or "")


def _sort_key(signal: Signal) -> tuple[int, date, str]:
    """Deterministic precedence: priority, then due date, then stable identity."""
    return (signal.priority, signal.due_at or date.min, signal.id)


def _is_eligible(signal: Signal, state: CoachingSignalState | None, now_utc: datetime) -> bool:
    """A due, grounded signal is eligible when it is neither suppressed nor cooling down."""
    if state is None:
        return True
    if state.suppressed_until is not None and _as_utc(state.suppressed_until) > now_utc:
        return False
    cooling_down = state.last_raised_at is not None and (
        _as_utc(state.last_raised_at) + signal.cooldown > now_utc
    )
    return not cooling_down


async def _load_states(db: AsyncSession, user_id: str) -> dict[StateKey, CoachingSignalState]:
    result = await db.execute(
        select(CoachingSignalState).where(CoachingSignalState.user_id == user_id)
    )
    return {(row.kind, row.ref_type, row.ref_id): row for row in result.scalars().all()}


async def _load_state(db: AsyncSession, user_id: str, signal: Signal) -> CoachingSignalState | None:
    """The state row for one signal identity, if it exists."""
    kind, ref_type, ref_id = _state_key(signal)
    result = await db.execute(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == kind,
            CoachingSignalState.ref_type == ref_type,
            CoachingSignalState.ref_id == ref_id,
        )
    )
    return result.scalar_one_or_none()


async def _get_or_create_state(
    db: AsyncSession, user_id: str, signal: Signal
) -> CoachingSignalState:
    kind, ref_type, ref_id = _state_key(signal)
    state = await _load_state(db, user_id, signal)
    if state is None:
        state = CoachingSignalState(user_id=user_id, kind=kind, ref_type=ref_type, ref_id=ref_id)
        db.add(state)
        await db.flush()
    return state


async def is_eligible(
    db: AsyncSession, user_id: str, signal: Signal, *, now: datetime | None = None
) -> bool:
    """True when a signal is neither suppressed nor cooling down.

    The delivery path (#183) asks this before raising a check-back, so "one
    raise per cooldown, silence after two ignores" is decided by the framework
    rather than re-derived by the caller. ``select_signal`` applies the same
    rule to every candidate.
    """
    state = await _load_state(db, user_id, signal)
    now_utc = await _resolve_now(db, user_id, now)
    return _is_eligible(signal, state, now_utc)


async def _collect_candidates(ctx: CoachContext, reads: Sequence[SignalRead]) -> list[Signal]:
    """Run the reads and keep only grounded, due, uniquely identified signals."""
    produced: list[Signal] = []
    for read in reads:
        try:
            read_signals = await read(ctx)
        except Exception:
            # One broken detector must not break the turn: log it and keep going.
            logger.warning("Coaching signal read failed; skipping it", exc_info=True)
            continue
        produced.extend(read_signals)

    due = [
        signal
        for signal in produced
        if signal.is_grounded and (signal.due_at is None or signal.due_at <= ctx.today)
    ]
    due.sort(key=_sort_key)
    deduped: dict[str, Signal] = {}
    for signal in due:
        # Same condition read twice (or twice in one turn) is one signal.
        deduped.setdefault(signal.id, signal)
    return list(deduped.values())


async def select_signal(
    ctx: CoachContext,
    *,
    reads: Sequence[SignalRead] | None = None,
    now: datetime | None = None,
) -> Signal | None:
    """Return exactly one signal for this turn, or ``None``.

    Eligible candidates that lose the turn are still persisted (insert-if-missing)
    so the next turn retries them after the winner's cooldown — the "11th signal"
    is never stuffed into the prompt or the bell.
    """
    resolved_reads = signal_reads.SIGNAL_READS if reads is None else reads
    candidates = await _collect_candidates(ctx, resolved_reads)
    if not candidates:
        return None

    now_utc = await _resolve_now(ctx.db, ctx.user_id, now)
    states = await _load_states(ctx.db, ctx.user_id)
    eligible = [
        signal
        for signal in candidates
        if _is_eligible(signal, states.get(_state_key(signal)), now_utc)
    ]
    if not eligible:
        return None

    created = False
    for signal in eligible:
        key = _state_key(signal)
        if key not in states:
            states[key] = CoachingSignalState(
                user_id=ctx.user_id, kind=key[0], ref_type=key[1], ref_id=key[2]
            )
            ctx.db.add(states[key])
            created = True
    if created:
        await ctx.db.flush()
        write_effect(EffectResource.coaching)

    return eligible[0]


async def record_signal_raised(
    db: AsyncSession,
    user_id: str,
    signal: Signal,
    *,
    now: datetime | None = None,
) -> CoachingSignalState:
    """Deterministically stamp a raise. The opener/delivery path calls this."""
    now_utc = await _resolve_now(db, user_id, now)
    state = await _get_or_create_state(db, user_id, signal)
    state.last_raised_at = now_utc.replace(tzinfo=None)
    state.raised_count += 1
    await db.flush()
    write_effect(EffectResource.coaching)
    return state


async def record_signal_outcome(
    db: AsyncSession,
    user_id: str,
    signal: Signal,
    outcome: str,
    *,
    now: datetime | None = None,
) -> CoachingSignalState:
    """Record how a raised signal ended; two consecutive ignores silence it."""
    if outcome not in SIGNAL_OUTCOMES:
        raise ValueError(f"Unknown signal outcome: {outcome!r}")
    now_utc = await _resolve_now(db, user_id, now)
    state = await _get_or_create_state(db, user_id, signal)
    if outcome == "ignored" and state.last_outcome == "ignored":
        state.suppressed_until = (now_utc + TWO_IGNORES_SUPPRESSION).replace(tzinfo=None)
    state.last_outcome = outcome
    await db.flush()
    write_effect(EffectResource.coaching)
    return state


async def suppress_signal(
    db: AsyncSession,
    user_id: str,
    signal: Signal,
    until: datetime,
) -> CoachingSignalState:
    """Silence a signal until ``until`` without recording an outcome.

    "Not now" is a deferral, not a judgement about the promise: it hides the
    card and keeps the loop honest (Android design §3). The instant must be
    tz-aware UTC or the caller's local midnight converted through the clock
    seam; it is stored naive like every other coaching timestamp.
    """
    state = await _get_or_create_state(db, user_id, signal)
    state.suppressed_until = _as_utc(until).replace(tzinfo=None)
    await db.flush()
    write_effect(EffectResource.coaching)
    return state


__all__ = [
    "is_eligible",
    "record_signal_outcome",
    "record_signal_raised",
    "select_signal",
    "suppress_signal",
]
