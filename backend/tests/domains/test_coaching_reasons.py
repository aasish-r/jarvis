"""Tests for the eight-reason taxonomy and the missed-reason-mix signal (#178).

Covers the closed enum, the legacy ``SessionMissedReason`` boundary mapping (the
existing data is never migrated), and the detector: occurrence-count sample,
stated sample size, minimum/dominance thresholds, consent gating and the
integration with the #173 signal framework. No surface is exercised because
wave 2 keeps the loop dark.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import get_args
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.domains.coaching.context import CoachContext
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reasons import (
    COMMITMENT_REASONS,
    LEGACY_MISSED_REASON_MAP,
    MISSED_REASON_MINIMUM,
    REASONS,
    Reason,
    commitment_reason_from_legacy,
    read_missed_reason_mix,
)
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.planner.schemas import MissedReason
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.models import UserSettings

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


async def _seed_miss(
    db,
    user_id: str,
    *,
    reason: str | None,
    offset: int,
    hour: int = 9,
    status: str = "missed",
) -> None:
    """One focus block plus its session feedback, oldest-first by ``offset`` days."""
    starts_at = datetime.combine(_day(offset), time(hour), tzinfo=UTC)
    block = TimeBlock(
        user_id=user_id,
        title="Focus session",
        block_type="focus",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        status=status,
    )
    db.add(block)
    await db.flush()
    db.add(
        SessionFeedback(
            user_id=user_id,
            time_block_id=block.id,
            focus_rating=None,
            work_rating=None,
            missed_reason=reason,
            note=None,
        )
    )
    await db.flush()


async def _seed_misses(db, user_id: str, reasons: list[str | None], *, start_offset: int = 1):
    for index, reason in enumerate(reasons):
        await _seed_miss(db, user_id, reason=reason, offset=start_offset + index)


async def _state_kinds(db, user_id: str) -> set[str]:
    result = await db.execute(
        select(CoachingSignalState.kind).where(CoachingSignalState.user_id == user_id)
    )
    return set(result.scalars().all())


def test_reason_taxonomy_is_the_closed_eight():
    assert {reason.value for reason in Reason} == EXPECTED_REASONS
    assert set(REASONS) == EXPECTED_REASONS
    assert set(COMMITMENT_REASONS) == EXPECTED_REASONS
    assert len(REASONS) == len(set(REASONS)) == 8


def test_legacy_reasons_map_onto_the_eight():
    assert set(LEGACY_MISSED_REASON_MAP) == set(get_args(MissedReason))
    assert {reason.value for reason in LEGACY_MISSED_REASON_MAP.values()} <= EXPECTED_REASONS


def test_four_legacy_reasons_have_fixed_mappings():
    assert commitment_reason_from_legacy("tired") is Reason.capacity
    assert commitment_reason_from_legacy("interrupted") is Reason.context_changed
    assert commitment_reason_from_legacy("avoiding") is Reason.avoidance
    assert commitment_reason_from_legacy("unclear_what_to_do") is Reason.unclear


def test_chose_something_else_maps_to_no_longer_matters():
    # Decided on issue #178: legacy rows never captured a replacement, so the
    # honest boundary value is "stopped mattering"; a named replacement is the
    # future disposition's ``replaced`` path instead.
    assert commitment_reason_from_legacy("chose_something_else") is (Reason.no_longer_matters)


def test_unknown_or_missing_legacy_reason_maps_to_none():
    assert commitment_reason_from_legacy(None) is None
    assert commitment_reason_from_legacy("") is None
    assert commitment_reason_from_legacy("burnout") is None


async def test_missed_reason_mix_returns_nothing_without_data(db, sample_user):
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_missed_reason_mix_needs_the_minimum_sample(db, sample_user):
    await _seed_misses(db, sample_user.id, ["tired", "tired", "tired", "tired"])
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_missed_reason_mix_needs_a_dominant_reason(db, sample_user):
    await _seed_misses(
        db,
        sample_user.id,
        ["tired", "tired", "interrupted", "interrupted", "avoiding"],
    )
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_missed_reason_mix_states_its_sample_size(db, sample_user):
    await _seed_misses(
        db,
        sample_user.id,
        ["tired", "tired", "tired", "tired", "tired", "tired", "interrupted", "interrupted"],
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


async def test_missed_reason_mix_considers_only_the_last_eight_misses(db, sample_user):
    # Four older misses would change the denominator if the read had no sample cap.
    await _seed_misses(
        db,
        sample_user.id,
        ["unclear", "unclear", "unclear", "unclear"],
        start_offset=20,
    )
    await _seed_misses(
        db,
        sample_user.id,
        ["tired", "tired", "tired", "tired", "tired", "tired", "interrupted", "interrupted"],
    )
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 8
    assert "8" in signals[0].statement
    assert "12" not in signals[0].statement


async def test_missed_reason_mix_counts_only_missed_sessions_with_a_reason(db, sample_user):
    await _seed_misses(db, sample_user.id, ["tired"] * 5)
    # A completed session with feedback and a missed block with no feedback are not misses
    # that can vote on a reason.
    await _seed_miss(db, sample_user.id, reason=None, offset=6, status="done")
    await _seed_miss(db, sample_user.id, reason=None, offset=7)
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    assert signals[0].sample_size == 5
    assert "5" in signals[0].statement


async def test_missed_reason_mix_skips_unmapped_legacy_values(db, sample_user):
    await _seed_misses(db, sample_user.id, ["tired"] * 6 + ["burnout", "burnout"])
    ctx = _ctx(db, sample_user)

    signals = await read_missed_reason_mix(ctx)

    assert len(signals) == 1
    # The last eight misses are the sample even though two rows could not be classified.
    assert signals[0].sample_size == 8
    assert "6" in signals[0].statement


async def test_missed_reason_mix_respects_calendar_timetable_consent(db, sample_user):
    await _seed_misses(db, sample_user.id, ["tired"] * 6)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "calendar_timetable": False},
        )
    )
    await db.flush()
    ctx = _ctx(db, sample_user)

    assert await read_missed_reason_mix(ctx) == []


async def test_missed_reason_mix_selects_through_the_signal_framework(db, sample_user):
    await _seed_misses(db, sample_user.id, ["avoiding"] * 6)
    ctx = _ctx(db, sample_user)

    selected = await select_signal(ctx, reads=(read_missed_reason_mix,), now=NOW)

    assert selected is not None
    assert selected.id == "missed_reason_mix::"
    assert await _state_kinds(db, sample_user.id) == {"missed_reason_mix"}
