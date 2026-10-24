"""Tests for the eight-reason taxonomy and the reason-mix signal (#178).

The reasons live on the item now (ADR-0035): a cancelled block's
``cancellation_reason`` and a skipped task's event reason. The detector keeps its
wire-stable kind while reading those, and these tests pin the occurrence-count
sample, the stated sample size, the minimum/dominance thresholds, consent gating
and the #173 signal-framework integration.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.domains.coaching.context import CoachContext
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reasons import (
    MISSED_REASON_MINIMUM,
    REASONS,
    Reason,
    read_missed_reason_mix,
)
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.models import UserSettings
from app.domains.tasks.models import Task
from app.domains.tasks.service import skip_task

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)
TODAY = date(2026, 10, 20)

EXPECTED_REASONS = {
    "no-cue",
    "capacity",
    "too-hard",
    "unclear",
    "avoidance",
    "no-longer-matters",
    "context-changed",
    "replaced",
}


def _ctx(db, user, **overrides) -> CoachContext:
    base = dict(db=db, user_id=user.id, today=TODAY, tz=IST)
    base.update(overrides)
    return CoachContext(**base)


def _day(offset: int) -> date:
    return TODAY - timedelta(days=offset)


async def _seed_drop(
    db, user_id: str, *, reason: str | None, offset: int, hour: int = 9
) -> TimeBlock:
    """One cancelled block, oldest-first by ``offset`` days."""
    starts_at = datetime.combine(_day(offset), time(hour), tzinfo=UTC)
    block = TimeBlock(
        user_id=user_id,
        title="Dropped focus",
        block_type="focus",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        status="cancelled",
        cancellation_reason=reason,
    )
    db.add(block)
    await db.flush()
    return block


async def _seed_drops(db, user_id: str, reasons: list[str | None], *, start_offset: int = 1):
    for index, reason in enumerate(reasons):
        await _seed_drop(db, user_id, reason=reason, offset=start_offset + index)


async def _seed_skipped_task(db, user_id: str, *, reason: str, offset: int = 1) -> Task:
    task = Task(
        user_id=user_id,
        title="Skipped task",
        status="confirmed",
        scheduled_date=_day(offset),
    )
    db.add(task)
    await db.flush()
    await skip_task(db, task, reason=reason)
    return task


async def _state_kinds(db, user_id: str) -> set[str]:
    result = await db.execute(
        select(CoachingSignalState.kind).where(CoachingSignalState.user_id == user_id)
    )
    return set(result.scalars().all())


def test_reason_taxonomy_is_the_closed_eight():
    assert {reason.value for reason in Reason} == EXPECTED_REASONS
    assert set(REASONS) == EXPECTED_REASONS
    assert len(REASONS) == len(set(REASONS)) == 8


async def test_reason_mix_returns_nothing_without_data(db, sample_user):
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_reason_mix_needs_the_minimum_sample(db, sample_user):
    await _seed_drops(db, sample_user.id, ["capacity", "capacity", "capacity", "capacity"])
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_reason_mix_needs_a_dominant_reason(db, sample_user):
    await _seed_drops(
        db,
        sample_user.id,
        ["capacity", "capacity", "context-changed", "context-changed", "avoidance"],
    )
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_reason_mix_states_its_sample_size(db, sample_user):
    await _seed_drops(
        db,
        sample_user.id,
        ["capacity"] * 6 + ["context-changed", "context-changed"],
    )
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    signal = signals[0]
    assert signal.kind == "missed_reason_mix"
    assert signal.priority == PRIORITY_PATTERN
    assert signal.severity == "info"
    assert signal.cooldown == COOLDOWN_PATTERN
    assert signal.sample_size == 8
    assert signal.minimum == MISSED_REASON_MINIMUM
    assert signal.is_grounded
    assert signal.ref_type is None
    assert signal.ref_id is None
    assert "6" in signal.statement
    assert "8" in signal.statement
    assert "too heavy" in signal.statement.lower()
    assert "shrink" in signal.question.lower() or "capacity" in signal.question.lower()


async def test_reason_mix_considers_only_the_last_eight_drops(db, sample_user):
    # Four older drops would change the denominator if the read had no sample cap.
    await _seed_drops(
        db,
        sample_user.id,
        ["unclear", "unclear", "unclear", "unclear"],
        start_offset=20,
    )
    await _seed_drops(
        db,
        sample_user.id,
        ["capacity"] * 6 + ["context-changed", "context-changed"],
    )
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 8
    assert "8" in signals[0].statement
    assert "12" not in signals[0].statement


async def test_reason_mix_counts_only_drops_that_carry_a_reason(db, sample_user):
    await _seed_drops(db, sample_user.id, ["capacity"] * 5)
    # A dropped block with no reason cannot vote; neither can a done block.
    await _seed_drop(db, sample_user.id, reason=None, offset=6)
    starts_at = datetime.combine(_day(7), time(9), tzinfo=UTC)
    db.add(
        TimeBlock(
            user_id=sample_user.id,
            title="Done focus",
            block_type="focus",
            source="manual",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
            status="done",
        )
    )
    await db.flush()
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 5
    assert "5" in signals[0].statement


async def test_reason_mix_reads_skipped_task_reasons_too(db, sample_user):
    await _seed_drops(db, sample_user.id, ["capacity"] * 4)
    await _seed_skipped_task(db, sample_user.id, reason="capacity", offset=5)
    await _seed_skipped_task(db, sample_user.id, reason="capacity", offset=6)
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 6
    assert "6" in signals[0].statement


async def test_reason_mix_skips_unclassifiable_stored_values(db, sample_user):
    # Only values from the closed eight can vote, but they stay in the denominator.
    await _seed_drops(db, sample_user.id, ["capacity"] * 6 + ["burnout", "burnout"])
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 8
    assert "6" in signals[0].statement


async def test_reason_mix_respects_calendar_timetable_consent(db, sample_user):
    await _seed_drops(db, sample_user.id, ["capacity"] * 6)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "calendar_timetable": False},
        )
    )
    await db.flush()
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_reason_mix_selects_through_the_signal_framework(db, sample_user):
    await _seed_drops(db, sample_user.id, ["avoidance"] * 6)
    ctx = _ctx(db, sample_user)

    selected = await select_signal(ctx, reads=(read_missed_reason_mix,), now=NOW)

    assert selected is not None
    assert selected.id == "missed_reason_mix::"
    assert await _state_kinds(db, sample_user.id) == {"missed_reason_mix"}
