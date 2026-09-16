"""Momentum: trailing window, quiet week, and per-series effort."""

from datetime import date, datetime, timedelta

from app.domains.planner.recurrence import ensure_series_materialized
from app.domains.planner.service import (
    complete_slot,
    create_slot,
    list_slots_for_day,
    momentum,
)

WEDNESDAY = date(2026, 1, 7)
MONDAY = date(2026, 1, 5)


async def _utc(db, sample_user) -> None:
    sample_user.timezone = "UTC"
    await db.flush()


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


async def _done_slot(db, sample_user, day: date):
    block = await create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": datetime(day.year, day.month, day.day, 9, 0),
            "ends_at": datetime(day.year, day.month, day.day, 10, 0),
            "title": "Writing",
            "life_area": "personal",
            "source": "manual",
        },
    )
    await complete_slot(db, sample_user.id, block)
    return block


async def test_momentum_counts_days_shown_up(db, sample_user):
    await _utc(db, sample_user)
    for offset in (0, 1, 2):
        await _done_slot(db, sample_user, WEDNESDAY - timedelta(days=offset))

    result = await momentum(db, sample_user.id, WEDNESDAY)

    assert result.date == WEDNESDAY
    assert result.window_days == 7
    assert len(result.days) == 7
    assert result.days[0].date == WEDNESDAY - timedelta(days=6)
    assert result.days[-1].date == WEDNESDAY
    assert result.days_shown_up == 3
    assert result.quiet_week is False


async def test_sparse_week_is_quiet(db, sample_user):
    await _utc(db, sample_user)
    await _done_slot(db, sample_user, WEDNESDAY)

    result = await momentum(db, sample_user.id, WEDNESDAY)

    assert result.days_shown_up == 1
    assert result.quiet_week is True


async def test_series_effort_uses_the_calendar_week(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": datetime(2026, 1, 5, 9, 0),
            "ends_at": datetime(2026, 1, 5, 10, 0),
            "title": "Morning writing",
            "life_area": "personal",
            "source": "manual",
            "recurrence": _recurrence("weekly", weekdays=[0, 2]),
        },
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 1, 11))
    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    await complete_slot(db, sample_user.id, monday)

    result = await momentum(db, sample_user.id, WEDNESDAY)

    assert len(result.series_effort) == 1
    effort = result.series_effort[0]
    assert effort.title == "Morning writing"
    assert effort.cadence == "Mon, Wed"
    assert effort.planned == 2
    assert effort.done == 1
