"""Calibration (#193): the coach's own error, stated honestly.

The readout is a diagnostic — a median ratio, a wrong count, a sample size and
the exact rule — never a score, target or kept-rate. These tests pin the
arithmetic, the >50% boundary (exactly 50% is not wrong), the confidence
contradiction in both directions, null confidence exclusion, honest empty data
and owner scoping.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domains.coaching.calibration import (
    COMMITMENT_CONFIDENCE_FORECAST,
    CONFIDENCE_DEFINITION,
    TASK_DURATION_DEFINITION,
    TASK_DURATION_FORECAST,
    confidence_calibration,
    confidence_is_wrong,
    duration_is_wrong,
    task_duration_forecast,
)
from app.domains.coaching.models import Commitment
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)
DATE_EARLY = date(2026, 10, 1)
DATE_LATE = date(2026, 10, 15)


def _local(day: date, hour: int = 9) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=IST).astimezone(UTC)


def _completed_at(day: date, hour: int = 12) -> datetime:
    """``Task.completed_at`` is stored naive UTC like every tasks timestamp."""
    return datetime.combine(day, time(hour), tzinfo=IST).astimezone(UTC).replace(tzinfo=None)


def _task(user_id: str, *, estimated_minutes: int | None, completed_on: date = TODAY) -> Task:
    return Task(
        user_id=user_id,
        title=f"Task {estimated_minutes}",
        status="done",
        estimated_minutes=estimated_minutes,
        completed_at=_completed_at(completed_on),
    )


def _block(
    user_id: str, *, minutes: int, day: date = TODAY, status: str = "done", hour: int = 9
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=minutes),
        status=status,
    )


async def _sample(
    db,
    user_id: str,
    *,
    estimated_minutes: int,
    actual_minutes: int,
    day: date = TODAY,
    block_status: str = "done",
) -> tuple[Task, TimeBlock]:
    task = _task(user_id, estimated_minutes=estimated_minutes, completed_on=day)
    block = _block(user_id, minutes=actual_minutes, day=day, status=block_status)
    db.add(task)
    db.add(block)
    block.tasks.append(task)
    await db.flush()
    return task, block


async def _commitment(
    db, user_id: str, *, confidence: int | None, status: str = "kept"
) -> Commitment:
    commitment = Commitment(
        user_id=user_id,
        what="Run twice this week",
        origin="conversation",
        check_back_at=TODAY,
        status=status,
        reason=None if status == "kept" else "capacity",
        confidence=confidence,
    )
    db.add(commitment)
    await db.flush()
    return commitment


def _ratio(actual: int, planned: int) -> float:
    return actual / planned


# --- the wrongness rules -----------------------------------------------------


def test_exactly_fifty_percent_either_way_is_not_wrong():
    assert duration_is_wrong(40, 60) is False  # +50%
    assert duration_is_wrong(40, 20) is False  # -50%
    assert duration_is_wrong(40, 61) is True  # +52.5%
    assert duration_is_wrong(40, 19) is True  # -52.5%


def test_confidence_is_contradicted_in_both_directions_only():
    assert confidence_is_wrong(5, kept=False) is True
    assert confidence_is_wrong(4, kept=False) is True
    assert confidence_is_wrong(1, kept=True) is True
    assert confidence_is_wrong(2, kept=True) is True
    # Confident and kept, unconfident and dropped: both consistent.
    assert confidence_is_wrong(5, kept=True) is False
    assert confidence_is_wrong(1, kept=False) is False
    # A 3 never contradicts.
    assert confidence_is_wrong(3, kept=True) is False
    assert confidence_is_wrong(3, kept=False) is False


# --- task duration -----------------------------------------------------------


@pytest.mark.asyncio
async def test_the_median_is_the_median_of_actual_over_planned(db, sample_user):
    # ratios 2.0, 1.0, 0.5 -> median 1.0; only 2.0 is wrong.
    await _sample(db, sample_user.id, estimated_minutes=30, actual_minutes=60)
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=40)
    await _sample(db, sample_user.id, estimated_minutes=50, actual_minutes=25)

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.forecast == TASK_DURATION_FORECAST
    assert readout.sample_size == 3
    assert readout.median_actual_over_planned == pytest.approx(1.0)
    assert readout.wrong_count == 1
    assert readout.definition == TASK_DURATION_DEFINITION
    assert "more than 50%" in readout.definition


@pytest.mark.asyncio
async def test_the_median_averages_the_two_middle_ratios(db, sample_user):
    # ratios 0.5, 0.75, 1.5, 2.0 -> (0.75 + 1.5) / 2 = 1.125
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=20)
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=30)
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=60)
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=80)

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.median_actual_over_planned == pytest.approx(1.125)
    assert readout.wrong_count == 1  # 2.0 only; 1.5 is exactly the boundary


@pytest.mark.asyncio
async def test_a_task_without_both_numbers_is_not_a_sample(db, sample_user):
    # No estimate at all.
    no_estimate = _task(sample_user.id, estimated_minutes=None)
    estimate_block = _block(sample_user.id, minutes=45)
    db.add(no_estimate)
    db.add(estimate_block)
    estimate_block.tasks.append(no_estimate)
    # An estimate with no measured block.
    db.add(_task(sample_user.id, estimated_minutes=30))
    # A measured block that was never done.
    await _sample(
        db, sample_user.id, estimated_minutes=20, actual_minutes=50, block_status="missed"
    )
    await db.flush()

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None
    assert readout.wrong_count == 0


@pytest.mark.asyncio
async def test_empty_data_is_honest(db, sample_user):
    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None
    assert readout.wrong_count == 0
    assert readout.definition == TASK_DURATION_DEFINITION


@pytest.mark.asyncio
async def test_multiple_done_blocks_are_summed_for_one_task(db, sample_user):
    task = _task(sample_user.id, estimated_minutes=60)
    first = _block(sample_user.id, minutes=30, day=TODAY - timedelta(days=1))
    second = _block(sample_user.id, minutes=60, day=TODAY)
    db.add(task)
    db.add(first)
    db.add(second)
    first.tasks.append(task)
    second.tasks.append(task)
    await db.flush()

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.sample_size == 1
    assert readout.median_actual_over_planned == pytest.approx(_ratio(90, 60))


@pytest.mark.asyncio
async def test_a_block_shared_by_two_tasks_measures_neither(db, sample_user):
    first = _task(sample_user.id, estimated_minutes=30)
    second = _task(sample_user.id, estimated_minutes=30)
    shared = _block(sample_user.id, minutes=60)
    db.add(first)
    db.add(second)
    db.add(shared)
    shared.tasks.extend([first, second])
    await db.flush()

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None


@pytest.mark.asyncio
async def test_since_filters_by_user_local_completion_date(db, sample_user):
    await _sample(db, sample_user.id, estimated_minutes=30, actual_minutes=30, day=DATE_EARLY)
    await _sample(db, sample_user.id, estimated_minutes=30, actual_minutes=60, day=DATE_LATE)

    readout = await task_duration_forecast(db, sample_user.id, since=DATE_LATE)

    assert readout.sample_size == 1
    assert readout.median_actual_over_planned == pytest.approx(2.0)


@pytest.mark.asyncio
async def test_another_users_durations_are_not_read(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _sample(db, other.id, estimated_minutes=30, actual_minutes=90)

    readout = await task_duration_forecast(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None


# --- confidence --------------------------------------------------------------


@pytest.mark.asyncio
async def test_confidence_contradiction_is_counted_with_its_sample_size(db, sample_user):
    await _commitment(db, sample_user.id, confidence=5, status="kept")  # consistent
    await _commitment(db, sample_user.id, confidence=4, status="dropped")  # wrong
    await _commitment(db, sample_user.id, confidence=2, status="moved")  # consistent
    await _commitment(db, sample_user.id, confidence=1, status="kept")  # wrong
    await _commitment(db, sample_user.id, confidence=3, status="kept")  # neutral
    await _commitment(db, sample_user.id, confidence=3, status="moved")  # neutral

    readout = await confidence_calibration(db, sample_user.id)

    assert readout.forecast == COMMITMENT_CONFIDENCE_FORECAST
    assert readout.sample_size == 6
    assert readout.wrong_count == 2
    # No duration ratio exists for confidence, so the median is None, not a score.
    assert readout.median_actual_over_planned is None
    assert readout.definition == CONFIDENCE_DEFINITION


@pytest.mark.asyncio
async def test_null_confidence_is_excluded(db, sample_user):
    await _commitment(db, sample_user.id, confidence=None, status="dropped")
    await _commitment(db, sample_user.id, confidence=None, status="kept")
    await _commitment(db, sample_user.id, confidence=4, status="kept")

    readout = await confidence_calibration(db, sample_user.id)

    assert readout.sample_size == 1
    assert readout.wrong_count == 0


@pytest.mark.asyncio
async def test_open_promises_are_not_samples(db, sample_user):
    await _commitment(db, sample_user.id, confidence=5, status="open")

    readout = await confidence_calibration(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None
    assert readout.wrong_count == 0


@pytest.mark.asyncio
async def test_empty_confidence_data_is_honest(db, sample_user):
    readout = await confidence_calibration(db, sample_user.id)

    assert readout.sample_size == 0
    assert readout.median_actual_over_planned is None
    assert readout.wrong_count == 0


@pytest.mark.asyncio
async def test_another_users_confidence_is_not_read(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _commitment(db, other.id, confidence=5, status="dropped")

    readout = await confidence_calibration(db, sample_user.id)

    assert readout.sample_size == 0
