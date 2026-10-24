"""Slot completion: transition rules, witness counts, and series milestones."""

from datetime import date, datetime, timedelta

import pytest

from app.core.effects import current_effects, drain_effects
from app.domains.planner.recurrence import ensure_series_materialized
from app.domains.planner.service import (
    complete_slot,
    create_slot,
    get_slot,
    list_slots_for_day,
    uncomplete_slot,
)

MONDAY = date(2026, 9, 14)


def _recurrence(freq: str, **overrides) -> dict:
    rule = {
        "freq": freq,
        "interval": 1,
        "weekdays": [],
        "month_day": None,
        "until": None,
        "count": None,
    }
    rule.update(overrides)
    return rule


async def _utc(db, sample_user) -> None:
    sample_user.timezone = "UTC"
    await db.flush()


async def _one_off(db, sample_user, hour: int, title: str = "Writing"):
    return await create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": datetime(2026, 9, 14, hour, 0),
            "ends_at": datetime(2026, 9, 14, hour + 1, 0),
            "title": title,
            "life_area": "personal",
            "source": "manual",
        },
    )


async def test_complete_transitions_and_witnesses_counts(db, sample_user):
    await _utc(db, sample_user)
    first = await _one_off(db, sample_user, 9)
    await _one_off(db, sample_user, 10)
    await _one_off(db, sample_user, 11)

    result = await complete_slot(db, sample_user.id, first)

    assert result.slot.status == "done"
    assert result.done_today == 1
    assert result.planned_today == 3
    assert result.summary == "That's 1 of 3 today."
    assert result.milestone is None


async def test_final_completion_uses_the_done_summary(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)

    result = await complete_slot(db, sample_user.id, block)

    assert result.done_today == 1
    assert result.planned_today == 1
    assert result.summary == "Done — that counts."


async def test_one_tick_completes_a_legacy_missed_slot(db, sample_user):
    """`missed` is a legacy row state; the tick is the resolution either way."""
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)
    block.status = "missed"
    await db.flush()
    drain_effects()

    result = await complete_slot(db, sample_user.id, block)

    assert result.slot.status == "done"
    assert result.done_today == 1
    assert result.planned_today == 1
    assert result.summary == "Done — that counts."
    assert result.milestone is None
    assert "momentum:2026-09-14" in current_effects()
    drain_effects()


async def test_completing_a_cancelled_slot_is_rejected(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)
    block.status = "cancelled"
    await db.flush()

    with pytest.raises(ValueError, match="only a planned or legacy missed"):
        await complete_slot(db, sample_user.id, block)


async def test_completing_an_already_done_slot_is_rejected(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)
    await complete_slot(db, sample_user.id, block)

    with pytest.raises(ValueError, match="only a planned or legacy missed"):
        await complete_slot(db, sample_user.id, block)


async def test_milestone_fires_once_at_ten_and_twenty_five(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": datetime(2026, 9, 14, 9, 0),
            "ends_at": datetime(2026, 9, 14, 10, 0),
            "title": "Morning writing",
            "life_area": "personal",
            "source": "manual",
            "recurrence": _recurrence("daily", count=25),
        },
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 11, 1))

    milestones = []
    for offset in range(25):
        day = MONDAY + timedelta(days=offset)
        block = (await list_slots_for_day(db, sample_user.id, day))[0]
        result = await complete_slot(db, sample_user.id, block)
        milestones.append(result.milestone)

    assert milestones[9] == "That's 10 times you've shown up for this."
    assert milestones[24] == "That's 25 times you've shown up for this."
    assert all(
        milestone is None for index, milestone in enumerate(milestones) if index not in (9, 24)
    )


async def test_one_off_completion_never_milestones(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)

    result = await complete_slot(db, sample_user.id, block)

    assert result.milestone is None
    assert (await get_slot(db, sample_user.id, block.id)).status == "done"


async def test_uncomplete_reopens_a_done_slot(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)
    await complete_slot(db, sample_user.id, block)

    reopened = await uncomplete_slot(db, sample_user.id, block)

    assert reopened.status == "planned"
    assert (await get_slot(db, sample_user.id, block.id)).status == "planned"


async def test_uncompleting_a_non_done_slot_is_rejected(db, sample_user):
    await _utc(db, sample_user)
    block = await _one_off(db, sample_user, 9)

    with pytest.raises(ValueError, match="only done"):
        await uncomplete_slot(db, sample_user.id, block)
