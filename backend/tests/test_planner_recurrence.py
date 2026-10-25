"""Recurring slot series: occurrence math, materialization, and edit scopes."""

from datetime import date, datetime, timedelta

import pytest

from app.domains.planner.models import SlotSeries
from app.domains.planner.recurrence import (
    MATERIALIZATION_CAP_DAYS,
    cadence_label,
    ensure_series_materialized,
    mask_from_weekdays,
    occurrence_dates,
    weekdays_from_mask,
)
from app.domains.planner.service import (
    complete_slot,
    create_slot,
    delete_slot,
    get_slot,
    list_slots_for_day,
    update_slot,
)
from app.domains.tasks.models import Task

MONDAY = date(2026, 9, 14)


def _fixed_today(day: date):
    async def _inner(db, user_id):
        return day

    return _inner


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


def _slot_data(**overrides) -> dict:
    data = {
        "block_type": "focus",
        "starts_at": datetime(2026, 9, 14, 9, 0),
        "ends_at": datetime(2026, 9, 14, 10, 0),
        "title": "Morning writing",
        "life_area": "personal",
        "source": "manual",
    }
    data.update(overrides)
    return data


async def _utc(db, sample_user) -> None:
    sample_user.timezone = "UTC"
    await db.flush()


async def _series_for(db, user_id: str) -> SlotSeries:
    from sqlalchemy import select

    return (
        (await db.execute(select(SlotSeries).where(SlotSeries.user_id == user_id)))
        .scalars()
        .first()
    )


def test_weekday_mask_round_trips():
    assert weekdays_from_mask("MTWTF--") == [0, 1, 2, 3, 4]
    assert weekdays_from_mask(None) == []
    assert mask_from_weekdays([0, 2, 4]) == "M-W-F--"


def test_cadence_labels():
    class _S:
        def __init__(self, **kw):
            self.freq = kw.get("freq", "weekly")
            self.interval = kw.get("interval", 1)
            self.dow_mask = kw.get("dow_mask")
            self.month_day = kw.get("month_day")

    assert cadence_label(_S(freq="daily")) == "Daily"
    assert cadence_label(_S(freq="daily", interval=3)) == "Every 3 days"
    assert cadence_label(_S(dow_mask="MTWTF--")) == "Weekdays"
    assert cadence_label(_S(dow_mask="M-W-F--")) == "Mon, Wed, Fri"
    assert cadence_label(_S(freq="monthly", month_day=1)) == "Monthly on the 1st"
    assert cadence_label(_S(freq="monthly", month_day=22)) == "Monthly on the 22nd"


def test_cadence_labels_keep_planner_interval_forms():
    class _S:
        def __init__(self, **kw):
            self.freq = kw.get("freq", "weekly")
            self.interval = kw.get("interval", 1)
            self.dow_mask = kw.get("dow_mask")
            self.month_day = kw.get("month_day")

    assert cadence_label(_S(freq="daily", interval=2)) == "Every 2 days"
    assert cadence_label(_S(dow_mask="M-W-F--", interval=2)) == "Every 2 weeks · Mon, Wed, Fri"
    assert cadence_label(_S(dow_mask="MTWTF--", interval=2)) == "Every 2 weeks · Weekdays"
    assert cadence_label(_S(freq="monthly", month_day=1, interval=2)) == (
        "Every 2 months on the 1st"
    )


def test_daily_occurrences_honour_interval_until_and_count():
    dates = occurrence_dates(
        freq="daily",
        interval=1,
        dow_mask=None,
        month_day=None,
        start_date=MONDAY,
        end_date=date(2026, 9, 17),
        count=None,
        through=date(2026, 9, 30),
    )
    assert dates == [date(2026, 9, 14), date(2026, 9, 15), date(2026, 9, 16), date(2026, 9, 17)]

    every_two = occurrence_dates(
        freq="daily",
        interval=2,
        dow_mask=None,
        month_day=None,
        start_date=MONDAY,
        end_date=None,
        count=3,
        through=date(2026, 9, 30),
    )
    assert every_two == [date(2026, 9, 14), date(2026, 9, 16), date(2026, 9, 18)]


def test_weekly_occurrences_respect_interval_and_weekdays():
    dates = occurrence_dates(
        freq="weekly",
        interval=1,
        dow_mask="M-W-F--",
        month_day=None,
        start_date=MONDAY,
        end_date=None,
        count=None,
        through=date(2026, 9, 27),
    )
    assert dates == [
        date(2026, 9, 14),
        date(2026, 9, 16),
        date(2026, 9, 18),
        date(2026, 9, 21),
        date(2026, 9, 23),
        date(2026, 9, 25),
    ]

    biweekly = occurrence_dates(
        freq="weekly",
        interval=2,
        dow_mask="M------",
        month_day=None,
        start_date=MONDAY,
        end_date=None,
        count=None,
        through=date(2026, 10, 31),
    )
    assert biweekly == [
        date(2026, 9, 14),
        date(2026, 9, 28),
        date(2026, 10, 12),
        date(2026, 10, 26),
    ]


def test_start_date_is_always_the_first_occurrence():
    # A Wednesday slot repeating Mon/Fri must still have its start date as the
    # first occurrence (RFC 5545), or creating the series fails.
    wednesday = date(2026, 9, 16)
    dates = occurrence_dates(
        freq="weekly",
        interval=1,
        dow_mask="M---F--",
        month_day=None,
        start_date=wednesday,
        end_date=None,
        count=None,
        through=date(2026, 9, 27),
    )
    assert dates == [
        date(2026, 9, 16),
        date(2026, 9, 18),
        date(2026, 9, 21),
        date(2026, 9, 25),
    ]


def test_monthly_occurrences_skip_months_without_the_day():
    dates = occurrence_dates(
        freq="monthly",
        interval=1,
        dow_mask=None,
        month_day=31,
        start_date=date(2026, 1, 31),
        end_date=None,
        count=None,
        through=date(2026, 5, 31),
    )
    assert dates == [
        date(2026, 1, 31),
        date(2026, 3, 31),
        date(2026, 5, 31),
    ]


async def test_create_recurring_slot_materializes_first_occurrence(db, sample_user):
    await _utc(db, sample_user)
    block = await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    assert block.series_id is not None
    assert block.starts_at == datetime(2026, 9, 14, 9, 0)
    assert (await list_slots_for_day(db, sample_user.id, MONDAY))[0].id == block.id


async def test_materialization_is_idempotent_and_advances_watermark(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    created = await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18))
    assert created == 4
    assert await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18)) == 0
    series = await _series_for(db, sample_user.id)
    assert series.materialized_through == date(2026, 9, 18)
    for day in (date(2026, 9, 15), date(2026, 9, 16), date(2026, 9, 17), date(2026, 9, 18)):
        assert len(await list_slots_for_day(db, sample_user.id, day)) == 1


async def test_materialization_caps_at_366_days_per_call(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(db, sample_user.id, _slot_data(recurrence=_recurrence("daily")))
    created = await ensure_series_materialized(db, sample_user.id, date(2027, 12, 31))
    assert created == MATERIALIZATION_CAP_DAYS
    series = await _series_for(db, sample_user.id)
    assert series.materialized_through == MONDAY + timedelta(days=MATERIALIZATION_CAP_DAYS)


async def test_scope_this_detaches_only_that_occurrence(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 16))
    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    updated = await update_slot(
        db, sample_user.id, wednesday, {"title": "Moved writing", "scope": "this"}
    )

    assert updated.series_id is None
    assert updated.title == "Moved writing"
    sibling = await get_slot(db, sample_user.id, monday.id)
    assert sibling.series_id is not None
    assert sibling.title == "Morning writing"


async def test_scope_all_applies_metadata_to_future_occurrences(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18))
    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    monday.status = "done"
    await db.flush()
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    await update_slot(db, sample_user.id, wednesday, {"title": "Deep work", "scope": "all"})

    assert (await _series_for(db, sample_user.id)).title == "Deep work"
    assert (await get_slot(db, sample_user.id, monday.id)).title == "Morning writing"
    for day in (date(2026, 9, 16), date(2026, 9, 17), date(2026, 9, 18)):
        assert (await list_slots_for_day(db, sample_user.id, day))[0].title == "Deep work"


async def test_scope_all_timing_change_rematerializes_future(db, sample_user, monkeypatch):
    import app.domains.planner.service as service

    monkeypatch.setattr(service, "today", _fixed_today(date(2026, 9, 16)))
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18))
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    await update_slot(
        db,
        sample_user.id,
        wednesday,
        {"scope": "all", "recurrence": _recurrence("weekly", weekdays=[0, 2, 4])},
    )

    assert await list_slots_for_day(db, sample_user.id, date(2026, 9, 17)) == []
    assert len(await list_slots_for_day(db, sample_user.id, date(2026, 9, 18))) == 1


async def test_scope_following_splits_series(db, sample_user, monkeypatch):
    import app.domains.planner.service as service

    monkeypatch.setattr(service, "today", _fixed_today(date(2026, 9, 16)))
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18))
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    new_block = await update_slot(
        db, sample_user.id, wednesday, {"title": "Later writing", "scope": "following"}
    )

    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    friday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 18)))[0]
    assert monday.title == "Morning writing"
    assert monday.series_id != new_block.series_id
    assert new_block.title == "Later writing"
    assert friday.title == "Later writing"
    old_series = await get_slot(db, sample_user.id, monday.id)
    assert old_series.series_id is not None


async def test_clear_recurrence_detaches_occurrence(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 16))
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    updated = await update_slot(db, sample_user.id, wednesday, {"clear_recurrence": True})

    assert updated.series_id is None
    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    assert monday.series_id is not None


async def test_delete_following_ends_series_and_removes_future(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 18))
    wednesday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)))[0]

    await delete_slot(db, sample_user.id, wednesday, scope="following")

    assert len(await list_slots_for_day(db, sample_user.id, MONDAY)) == 1
    assert len(await list_slots_for_day(db, sample_user.id, date(2026, 9, 15))) == 1
    assert await list_slots_for_day(db, sample_user.id, date(2026, 9, 16)) == []
    assert await list_slots_for_day(db, sample_user.id, date(2026, 9, 18)) == []
    assert (await _series_for(db, sample_user.id)).end_date == date(2026, 9, 15)


async def test_delete_all_nulls_past_series_links(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db,
        sample_user.id,
        _slot_data(
            starts_at=datetime(2020, 1, 6, 9, 0),
            ends_at=datetime(2020, 1, 6, 10, 0),
            recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]),
        ),
    )
    await ensure_series_materialized(db, sample_user.id, date(2020, 1, 10))
    monday = (await list_slots_for_day(db, sample_user.id, date(2020, 1, 6)))[0]

    await delete_slot(db, sample_user.id, monday, scope="all")

    assert await _series_for(db, sample_user.id) is None
    assert (await get_slot(db, sample_user.id, monday.id)).series_id is None


async def test_recurring_slot_rejects_linked_tasks(db, sample_user):
    await _utc(db, sample_user)
    task = Task(user_id=sample_user.id, title="Write intro", status="confirmed")
    db.add(task)
    await db.flush()

    with pytest.raises(ValueError, match="can't link tasks"):
        await create_slot(
            db,
            sample_user.id,
            _slot_data(recurrence=_recurrence("daily"), task_ids=[task.id]),
        )


async def test_completing_a_past_occurrence_does_not_rewrite_series(db, sample_user):
    await _utc(db, sample_user)
    await create_slot(
        db, sample_user.id, _slot_data(recurrence=_recurrence("weekly", weekdays=[0, 1, 2, 3, 4]))
    )
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 16))
    monday = (await list_slots_for_day(db, sample_user.id, MONDAY))[0]
    result = await complete_slot(db, sample_user.id, monday)
    assert result.slot.status == "done"
    assert result.milestone is None
    # The series keeps producing future planned occurrences.
    await ensure_series_materialized(db, sample_user.id, date(2026, 9, 21))
    next_monday = (await list_slots_for_day(db, sample_user.id, date(2026, 9, 21)))[0]
    assert next_monday.status == "planned"
