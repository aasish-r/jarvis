"""The ``task_stale`` signal read (#222).

An open card parked at least 14 days, or explicitly moved at least three times,
is one grounded observation. The tests pin the thresholds and the real numbers
the statement carries — the coach may not claim a number it did not measure.
"""

from datetime import date, datetime, timedelta

from app.domains.coaching.context import coach_context
from app.domains.coaching.delivery import DEFAULT_TIER, INSTANT_ALLOWLIST, tier_for_kind
from app.domains.coaching.signals import (
    COOLDOWN_TASK_STALE,
    PRIORITY_DUE_TASK,
    PRIORITY_PATTERN,
    PRIORITY_TASK_STALE,
)
from app.domains.coaching.task_stale import TASK_STALE_SIGNAL_KIND, task_stale_read
from app.domains.tasks.models import Task

DAY = date(2026, 10, 23)


async def _task(db, user_id: str, title: str = "Old card", **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _stale_signals(db, user_id: str):
    ctx = await coach_context(db, user_id, today=DAY)
    return await task_stale_read(ctx)


def test_task_stale_sits_between_due_and_pattern_priority():
    assert PRIORITY_DUE_TASK < PRIORITY_TASK_STALE < PRIORITY_PATTERN
    assert timedelta(days=7) == COOLDOWN_TASK_STALE


def test_task_stale_defaults_to_the_digest_tier():
    assert TASK_STALE_SIGNAL_KIND not in INSTANT_ALLOWLIST
    assert tier_for_kind(TASK_STALE_SIGNAL_KIND) == DEFAULT_TIER


async def test_a_carried_card_parked_fifteen_days_raises_with_the_real_number(db, sample_user):
    task = await _task(
        db, sample_user.id, status="scheduled", scheduled_date=DAY - timedelta(days=15)
    )

    signals = await _stale_signals(db, sample_user.id)

    assert len(signals) == 1
    signal = signals[0]
    assert signal.kind == TASK_STALE_SIGNAL_KIND
    assert signal.priority == PRIORITY_TASK_STALE
    assert signal.severity == "info"
    assert signal.sample_size == 15
    assert signal.minimum == 14
    assert signal.cooldown == timedelta(days=7)
    assert signal.ref_type == "task"
    assert signal.ref_id == task.id
    assert "Parked 15 days" in signal.statement
    assert signal.is_grounded


async def test_an_unscheduled_card_parks_from_the_day_it_landed(db, sample_user):
    task = await _task(
        db,
        sample_user.id,
        created_at=datetime(2026, 10, 3, 12, 0, 0),  # DAY - 20
    )

    signals = await _stale_signals(db, sample_user.id)

    assert len(signals) == 1
    assert signals[0].sample_size == 20
    assert signals[0].minimum == 14
    assert "Parked 20 days" in signals[0].statement
    assert signals[0].ref_id == task.id


async def test_a_card_moved_three_times_raises_with_the_move_count(db, sample_user):
    task = await _task(
        db,
        sample_user.id,
        created_at=datetime(2026, 10, 21, 12, 0, 0),  # DAY - 2: not parked long
        deferred_count=3,
    )

    signals = await _stale_signals(db, sample_user.id)

    assert len(signals) == 1
    assert signals[0].sample_size == 3
    assert signals[0].minimum == 3
    assert "Moved 3×" in signals[0].statement
    assert signals[0].ref_id == task.id


async def test_below_thresholds_and_closed_cards_do_not_raise(db, sample_user):
    await _task(db, sample_user.id, status="scheduled", scheduled_date=DAY - timedelta(days=13))
    await _task(db, sample_user.id, deferred_count=2)
    await _task(db, sample_user.id, status="scheduled", scheduled_date=DAY)
    await _task(
        db,
        sample_user.id,
        status="done",
        scheduled_date=DAY - timedelta(days=30),
        completed_at=datetime(2026, 10, 23, 10, 0, 0),
    )
    deleted = await _task(db, sample_user.id, scheduled_date=DAY - timedelta(days=30))
    deleted.deleted_at = datetime(2026, 10, 22, 10, 0, 0)
    await db.flush()

    assert await _stale_signals(db, sample_user.id) == []
