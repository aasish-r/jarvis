"""Tests for the coaching signal framework (#173).

Covers the value type, the deterministic one-signal-per-turn selection rule, the
state row (cooldown, suppression, two-ignore decay), the 11th-signal persistence
rule, and the declared read tuple. No surface is exercised because the framework
ships none.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.effects import current_effects, drain_effects
from app.core.time import today as user_today
from app.domains.coaching.context import CoachContext, coach_context
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SIGNAL_READS, SignalRead
from app.domains.coaching.service import (
    record_signal_outcome,
    record_signal_raised,
    select_signal,
)
from app.domains.coaching.signals import (
    COOLDOWN_DUE_COMMITMENT,
    COOLDOWN_FRESH_JOURNAL,
    COOLDOWN_PATTERN,
    PRIORITY_DUE_COMMITMENT,
    PRIORITY_FRESH_JOURNAL,
    PRIORITY_PATTERN,
    TWO_IGNORES_SUPPRESSION,
    Signal,
)
from app.domains.suggestions.models import Suggestion

IST = ZoneInfo("Asia/Kolkata")
# 2026-10-20 14:30 IST — the instant the tests treat as "now".
NOW = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)
TODAY = date(2026, 10, 20)


def _signal(**overrides) -> Signal:
    base = dict(
        kind="pattern_demo",
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=3,
        minimum=3,
        statement="Two of your last three Tuesday runs were missed.",
        question="Want to move Tuesday?",
        cooldown=COOLDOWN_PATTERN,
    )
    base.update(overrides)
    return Signal(**base)


def _ctx(db, user, **overrides) -> CoachContext:
    base = dict(db=db, user_id=user.id, today=TODAY, tz=IST)
    base.update(overrides)
    return CoachContext(**base)


def _read(*signals: Signal) -> SignalRead:
    async def read(_ctx: CoachContext) -> list[Signal]:
        return list(signals)

    return read


async def _states(db, user_id: str) -> list[CoachingSignalState]:
    result = await db.execute(
        select(CoachingSignalState).where(CoachingSignalState.user_id == user_id)
    )
    return list(result.scalars().all())


def test_signal_derives_a_stable_id_and_validates_its_fields():
    assert _signal().id == "pattern_demo::"
    assert _signal(ref_type="commitment", ref_id="c1").id == "pattern_demo:commitment:c1"
    assert _signal(sample_size=2, minimum=3).is_grounded is False
    assert _signal(sample_size=3, minimum=3).is_grounded is True

    with pytest.raises(ValueError):
        _signal(priority=0)
    with pytest.raises(ValueError):
        _signal(minimum=0)
    with pytest.raises(ValueError):
        _signal(cooldown=timedelta(seconds=-1))
    with pytest.raises(ValueError):
        _signal(severity="nope")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        _signal(ref_type="commitment")
    with pytest.raises(ValueError):
        _signal(ref_id="c1")


async def test_coach_context_uses_the_user_local_clock(db, sample_user):
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()

    ctx = await coach_context(db, sample_user.id)

    assert ctx.tz == IST
    assert ctx.today == await user_today(db, sample_user.id)
    assert ctx.user_id == sample_user.id


async def test_ungrounded_or_not_yet_due_signals_are_never_selected(db, sample_user):
    ctx = _ctx(db, sample_user)

    ungrounded = _signal(kind="ungrounded", sample_size=2, minimum=3)
    future = _signal(kind="future", due_at=TODAY + timedelta(days=1))
    due_today = _signal(kind="due_today", due_at=TODAY)

    assert await select_signal(ctx, reads=(_read(ungrounded, future),), now=NOW) is None
    selected = await select_signal(ctx, reads=(_read(ungrounded, future, due_today),), now=NOW)
    assert selected is not None
    assert selected.id == due_today.id


async def test_priority_order_is_commitment_then_journal_then_pattern(db, sample_user):
    ctx = _ctx(db, sample_user)
    due = _signal(
        kind="commitment_due",
        priority=PRIORITY_DUE_COMMITMENT,
        cooldown=COOLDOWN_DUE_COMMITMENT,
        ref_type="commitment",
        ref_id="c1",
    )
    journal = _signal(
        kind="journal_offer",
        priority=PRIORITY_FRESH_JOURNAL,
        cooldown=COOLDOWN_FRESH_JOURNAL,
        ref_type="input_source",
        ref_id="j1",
    )
    pattern = _signal(kind="pattern_demo")
    # Read order is deliberately reversed: priority, not declaration order, decides.
    read = _read(pattern, journal, due)

    first = await select_signal(ctx, reads=(read,), now=NOW)
    assert first is not None and first.id == due.id
    await record_signal_raised(db, sample_user.id, first, now=NOW)

    second = await select_signal(ctx, reads=(read,), now=NOW)
    assert second is not None and second.id == journal.id
    await record_signal_raised(db, sample_user.id, second, now=NOW)

    third = await select_signal(ctx, reads=(read,), now=NOW)
    assert third is not None and third.id == pattern.id
    await record_signal_raised(db, sample_user.id, third, now=NOW)

    assert await select_signal(ctx, reads=(read,), now=NOW) is None


async def test_two_due_signals_raise_one_and_the_state_records_both(db, sample_user):
    """DoD: two signals due on the same turn produce one raised signal."""
    ctx = _ctx(db, sample_user)
    first = _signal(
        kind="commitment_due",
        priority=PRIORITY_DUE_COMMITMENT,
        cooldown=COOLDOWN_DUE_COMMITMENT,
        ref_type="commitment",
        ref_id="c1",
    )
    second = _signal(
        kind="journal_offer",
        priority=PRIORITY_FRESH_JOURNAL,
        cooldown=COOLDOWN_FRESH_JOURNAL,
        ref_type="input_source",
        ref_id="j1",
    )
    read = _read(first, second)

    selected = await select_signal(ctx, reads=(read,), now=NOW)
    assert selected is not None and selected.id == first.id

    states = {state.kind: state for state in await _states(db, sample_user.id)}
    assert set(states) == {first.kind, second.kind}
    assert all(state.raised_count == 0 for state in states.values())

    await record_signal_raised(db, sample_user.id, selected, now=NOW)
    states = {state.kind: state for state in await _states(db, sample_user.id)}
    assert states[first.kind].raised_count == 1
    assert states[first.kind].last_raised_at == NOW.replace(tzinfo=None)
    assert states[second.kind].raised_count == 0

    # The first is now cooling down, so the second gets the next turn.
    next_signal = await select_signal(ctx, reads=(read,), now=NOW)
    assert next_signal is not None and next_signal.id == second.id


async def test_cooldown_blocks_until_the_boundary(db, sample_user):
    ctx = _ctx(db, sample_user)
    signal = _signal(kind="pattern_demo", cooldown=timedelta(hours=2))
    read = _read(signal)
    await record_signal_raised(db, sample_user.id, signal, now=NOW)

    before = NOW + timedelta(hours=2) - timedelta(seconds=1)
    assert await select_signal(ctx, reads=(read,), now=before) is None

    at_boundary = await select_signal(ctx, reads=(read,), now=NOW + timedelta(hours=2))
    assert at_boundary is not None and at_boundary.id == signal.id


async def test_suppressed_signal_waits_until_suppression_expires(db, sample_user):
    ctx = _ctx(db, sample_user)
    signal = _signal(kind="pattern_demo", cooldown=timedelta(hours=1))
    read = _read(signal)
    state = await record_signal_raised(db, sample_user.id, signal, now=NOW)
    state.suppressed_until = (NOW + timedelta(days=2)).replace(tzinfo=None)
    await db.flush()

    assert await select_signal(ctx, reads=(read,), now=NOW + timedelta(hours=2)) is None
    revived = await select_signal(ctx, reads=(read,), now=NOW + timedelta(days=2))
    assert revived is not None and revived.id == signal.id


async def test_two_consecutive_ignores_suppress_the_signal(db, sample_user):
    signal = _signal(kind="pattern_demo", cooldown=timedelta(hours=1))
    await record_signal_raised(db, sample_user.id, signal, now=NOW)
    first_ignore = await record_signal_outcome(db, sample_user.id, signal, "ignored", now=NOW)
    assert first_ignore.suppressed_until is None

    later = NOW + timedelta(hours=2)
    await record_signal_raised(db, sample_user.id, signal, now=later)
    second_ignore = await record_signal_outcome(db, sample_user.id, signal, "ignored", now=later)

    expected = (later + TWO_IGNORES_SUPPRESSION).replace(tzinfo=None)
    assert second_ignore.last_outcome == "ignored"
    assert second_ignore.suppressed_until == expected

    ctx = _ctx(db, sample_user)
    assert await select_signal(ctx, reads=(_read(signal),), now=later) is None


async def test_an_answered_signal_resets_the_ignore_chain(db, sample_user):
    signal = _signal(kind="pattern_demo", cooldown=timedelta(hours=1))
    await record_signal_raised(db, sample_user.id, signal, now=NOW)
    await record_signal_outcome(db, sample_user.id, signal, "ignored", now=NOW)
    await record_signal_raised(db, sample_user.id, signal, now=NOW + timedelta(hours=2))
    state = await record_signal_outcome(
        db, sample_user.id, signal, "answered", now=NOW + timedelta(hours=2)
    )
    assert state.last_outcome == "answered"
    assert state.suppressed_until is None


async def test_unknown_outcome_is_rejected(db, sample_user):
    signal = _signal(kind="pattern_demo")
    with pytest.raises(ValueError, match="Unknown signal outcome"):
        await record_signal_outcome(db, sample_user.id, signal, "nope")


async def test_eleventh_signal_is_persisted_and_retried_one_per_turn(db, sample_user):
    ctx = _ctx(db, sample_user)
    signals = [
        _signal(kind=f"pattern_{index:02d}", cooldown=timedelta(days=1)) for index in range(11)
    ]
    read = _read(*signals)

    raised: list[str] = []
    now = NOW
    for _ in range(12):
        selected = await select_signal(ctx, reads=(read,), now=now)
        if selected is None:
            break
        assert isinstance(selected, Signal)  # exactly one, never a batch
        raised.append(selected.id)
        await record_signal_raised(db, sample_user.id, selected, now=now)
        now += timedelta(hours=1)  # earlier raises stay in their 1-day cooldown

    assert len(await _states(db, sample_user.id)) == 11
    assert raised == [signal.id for signal in sorted(signals, key=lambda s: s.id)]
    assert len(set(raised)) == 11

    # Nothing was delivered: the framework never creates a bell item.
    suggestions = await db.execute(select(Suggestion).where(Suggestion.user_id == sample_user.id))
    assert list(suggestions.scalars().all()) == []


async def test_tie_break_is_independent_of_read_order(db, sample_user):
    ctx = _ctx(db, sample_user)
    alpha = _signal(kind="alpha_signal")
    beta = _signal(kind="beta_signal")

    first = await select_signal(ctx, reads=(_read(beta, alpha),), now=NOW)
    assert first is not None and first.id == alpha.id

    second = await select_signal(ctx, reads=(_read(alpha, beta),), now=NOW)
    assert second is not None and second.id == alpha.id


async def test_a_failing_read_does_not_block_the_others(db, sample_user):
    async def broken(_ctx: CoachContext) -> list[Signal]:
        raise RuntimeError("detector exploded")

    good = _signal(kind="pattern_demo")
    selected = await select_signal(_ctx(db, sample_user), reads=(broken, _read(good)), now=NOW)
    assert selected is not None and selected.id == good.id


async def test_declared_reads_include_the_installed_detectors(db, sample_user):
    """The registered reads are the detectors that have shipped so far."""
    from app.domains.coaching.day_loop import unclosed_day_read
    from app.domains.coaching.reasons import read_missed_reason_mix

    assert [read.__name__ for read in SIGNAL_READS] == [
        "timetable_gap_read",
        "read_missed_reason_mix",
        "unclosed_day_read",
        "free_block_read",
        "sleep_deviation_read",
        "health_context_read",
    ]
    assert SIGNAL_READS[1] is read_missed_reason_mix
    assert SIGNAL_READS[2] is unclosed_day_read
    # On an empty account none of the real reads has anything to say, so the
    # framework still selects nothing.
    assert await select_signal(_ctx(db, sample_user), now=NOW) is None


async def test_state_rows_are_unique_per_signal_condition(db, sample_user):
    ctx = _ctx(db, sample_user)
    signal = _signal(kind="pattern_demo", ref_type="commitment", ref_id="c1")
    await select_signal(ctx, reads=(_read(signal),), now=NOW)
    await select_signal(ctx, reads=(_read(signal),), now=NOW)
    await record_signal_raised(db, sample_user.id, signal, now=NOW)
    await record_signal_raised(db, sample_user.id, signal, now=NOW + timedelta(hours=1))

    rows = await _states(db, sample_user.id)
    assert len(rows) == 1
    assert rows[0].raised_count == 2

    other_ref = _signal(kind="pattern_demo", ref_type="commitment", ref_id="c2")
    await record_signal_raised(db, sample_user.id, other_ref, now=NOW)
    assert len(await _states(db, sample_user.id)) == 2


async def test_state_writes_declare_the_coaching_effect(db, sample_user):
    drain_effects()
    signal = _signal(kind="pattern_demo")
    await select_signal(_ctx(db, sample_user), reads=(_read(signal),), now=NOW)
    assert "coaching" in current_effects()

    drain_effects()
    await record_signal_raised(db, sample_user.id, signal, now=NOW)
    assert "coaching" in current_effects()

    drain_effects()
    await record_signal_outcome(db, sample_user.id, signal, "answered", now=NOW)
    assert "coaching" in current_effects()
