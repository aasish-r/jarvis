"""The day loop (#182): dispositions, the day's items, and plan vs actual.

The gesture that ends an item resolves it: a tick writes done, a cancel writes
dropped. There is no auto-miss sweep and no machine guess; this file pins the
explicit outcome (with an optional, still-validated reason), the write reaching
the owning domain's own service, and the reconciliation reading nothing the user
did not record.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.dispositions import (
    list_day_items,
    plan_vs_actual,
    set_disposition,
    unresolved_day_items,
)
from app.domains.coaching.reasons import REASONS
from app.domains.gcal.models import GCalBusyDay, GCalBusyInterval, GCalConnection
from app.domains.planner.models import SlotSeries, TimeBlock
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)
YESTERDAY = TODAY - timedelta(days=1)


# --- helpers -----------------------------------------------------------------


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def _block(
    user_id: str,
    *,
    day: date = TODAY,
    hour: int = 9,
    minutes: int = 45,
    status: str = "planned",
    block_type: str = "focus",
    title: str = "Deep work",
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title=title,
        block_type=block_type,
        source="manual",
        starts_at=start.astimezone(UTC),
        ends_at=(start + timedelta(minutes=minutes)).astimezone(UTC),
        status=status,
    )


def _task(
    user_id: str,
    *,
    day: date | None = TODAY,
    status: str = "confirmed",
    title: str = "Write the report",
    estimated_minutes: int | None = 30,
) -> Task:
    task = Task(
        user_id=user_id,
        title=title,
        status=status,
        scheduled_date=day,
        estimated_minutes=estimated_minutes,
    )
    return task


async def _dispositions(db, user_id: str) -> list[CoachingDisposition]:
    result = await db.execute(
        select(CoachingDisposition).where(CoachingDisposition.user_id == user_id)
    )
    return list(result.scalars().all())


async def _seed_calendar(
    db,
    user_id: str,
    busy: dict[date, list[tuple[datetime, datetime]]],
    *,
    connected: bool = True,
) -> None:
    """Write a fresh calendar cache (or nothing at all) for some local days."""
    if not connected:
        return
    stamp = datetime.now(UTC).replace(tzinfo=None)
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    for local_date, intervals in busy.items():
        db.add(
            GCalBusyDay(
                user_id=user_id,
                local_date=local_date,
                timezone=str(IST),
                busy_seconds=sum(int((end - start).total_seconds()) for start, end in intervals),
                event_count=len(intervals),
                synced_at=stamp,
            )
        )
        for index, (start, end) in enumerate(intervals):
            db.add(
                GCalBusyInterval(
                    user_id=user_id,
                    local_date=local_date,
                    starts_at=start.astimezone(UTC),
                    ends_at=end.astimezone(UTC),
                    all_day=False,
                    source_calendar_id="primary",
                    source_event_id=f"evt-{local_date.isoformat()}-{index}",
                )
            )
    await db.flush()


# --- the day's items ---------------------------------------------------------


async def test_list_day_items_collects_blocks_and_tasks(db, sample_user):
    block = _block(sample_user.id)
    task = _task(sample_user.id)
    # Noise that must not be part of today's loop.
    other_day = _block(sample_user.id, day=TODAY + timedelta(days=1), title="Tomorrow")
    deleted = _task(sample_user.id, title="Deleted")
    deleted.deleted_at = datetime.now(UTC).replace(tzinfo=None)
    skipped = _task(sample_user.id, status="skipped", title="Skipped")
    break_block = _block(sample_user.id, block_type="break", title="Lunch")
    db.add_all([block, task, other_day, deleted, skipped, break_block])
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    ids = {(item.ref_type, item.ref_id) for item in items}
    assert ("time_block", block.id) in ids
    assert ("task", task.id) in ids
    assert not {other_day.id, deleted.id, skipped.id, break_block.id} & {
        item.ref_id for item in items
    }
    by_id = {item.ref_id: item for item in items}
    assert by_id[block.id].status == "planned"
    assert by_id[block.id].minutes == 45
    assert by_id[task.id].status == "open"
    assert by_id[task.id].minutes == 30


async def test_missed_block_status_is_surfaced_as_missed(db, sample_user):
    block = _block(sample_user.id, status="missed")
    db.add(block)
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    assert [item.status for item in items] == ["missed"]


# --- disposition validation --------------------------------------------------


async def test_moved_needs_no_reason_but_an_unknown_one_is_rejected(db, sample_user):
    """A move says *where*; the reason is optional (#207)."""
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="moved",
        reason=None,
    )
    assert disposition.status == "moved"
    assert disposition.reason is None

    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="moved",
            reason="too-ambitious",
        )


async def test_dropping_needs_no_reason(db, sample_user):
    """The gesture is the record: a dropped item can stand without a reason."""
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason=None,
    )

    assert disposition.status == "dropped"
    assert disposition.reason is None
    assert block.status == "cancelled"
    assert len(await _dispositions(db, sample_user.id)) == 1


async def test_a_blank_drop_reason_is_treated_as_none(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason="   ",
    )

    assert disposition.reason is None
    assert block.status == "cancelled"


async def test_done_is_one_tap_and_needs_no_reason(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="done",
        reason=None,
    )
    assert disposition.status == "done"
    assert disposition.reason is None


async def test_a_reason_off_the_taxonomy_is_rejected(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="too-ambitious",
        )


async def test_all_eight_reasons_are_accepted(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    for reason in REASONS:
        disposition = await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason=reason,
        )
        assert disposition.reason == reason
    assert len(REASONS) == 8
    assert len(await _dispositions(db, sample_user.id)) == 1


async def test_disposition_is_scoped_to_the_owner(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    block = _block(other.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not found"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="capacity",
        )
    assert await _dispositions(db, sample_user.id) == []


async def test_disposition_must_match_the_day_it_is_given(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not on"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="capacity",
            day=YESTERDAY,
        )


# --- the write reaches the owning domain ------------------------------------


async def test_done_completes_the_linked_block(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    assert block.status == "done"
    assert disposition.status == "done"
    assert (disposition.ref_type, disposition.ref_id) == ("time_block", block.id)


async def test_done_completes_the_linked_task(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    await set_disposition(
        db, sample_user.id, ref_type="task", ref_id=task.id, status="done", reason="unclear"
    )

    assert task.status == "done"
    assert task.completed_at is not None


async def test_dropped_cancels_a_planned_block(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason="no-longer-matters",
        note="not needed any more",
    )

    assert block.status == "cancelled"
    assert block.cancellation_reason == "not needed any more"


# --- a drop carries its recurrence scope (#223) ------------------------------


async def test_dropping_a_recurring_block_this_scope_cancels_one_occurrence(db, sample_user):
    from app.domains.planner.service import list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]
    series_id = today_block.series_id

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="dropped",
        reason=None,
        day=TODAY,
        scope="this",
    )

    assert today_block.status == "cancelled"
    tomorrow = (await list_slots_for_day(db, sample_user.id, TODAY + timedelta(days=1)))[0]
    assert tomorrow.status == "planned"
    assert tomorrow.series_id == series_id


async def test_dropping_a_recurring_block_following_scope_ends_the_series(db, sample_user):
    from app.domains.planner.service import list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="dropped",
        reason=None,
        day=TODAY,
        scope="following",
    )

    assert disposition.status == "dropped"
    # This occurrence and everything after it are gone; the series ends before it.
    assert await list_slots_for_day(db, sample_user.id, TODAY) == []
    assert await list_slots_for_day(db, sample_user.id, TODAY + timedelta(days=1)) == []
    series = (
        await db.execute(select(SlotSeries).where(SlotSeries.user_id == sample_user.id))
    ).scalar_one()
    assert series.end_date == TODAY - timedelta(days=1)


async def test_dropping_a_recurring_block_all_scope_deletes_the_series(db, sample_user):
    from app.domains.planner.service import list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="dropped",
        reason=None,
        day=TODAY,
        scope="all",
    )

    assert disposition.status == "dropped"
    series = (
        await db.execute(select(SlotSeries).where(SlotSeries.user_id == sample_user.id))
    ).scalar_one_or_none()
    assert series is None
    await db.refresh(today_block)
    assert today_block.series_id is None


async def test_a_drop_scope_is_validated_and_belongs_only_to_a_drop(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="drop scope"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="dropped",
            reason=None,
            scope="sometimes",
        )
    with pytest.raises(ValueError, match="only applies when dropping"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason=None,
            scope="all",
        )
    with pytest.raises(ValueError, match="only applies when dropping"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="moved",
            reason=None,
            scope="this",
        )
    assert await _dispositions(db, sample_user.id) == []


async def test_a_one_off_block_cannot_drop_with_a_series_scope(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="isn't part of a repeating series"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="dropped",
            reason=None,
            scope="following",
        )


async def test_a_reason_is_still_validated_when_a_scope_is_sent(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="dropped",
            reason="too-ambitious",
            scope="all",
        )


async def test_a_disposition_is_one_row_per_item(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    first = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )
    second = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="done",
        reason="capacity",
    )

    assert first.id == second.id
    rows = await _dispositions(db, sample_user.id)
    assert len(rows) == 1
    assert rows[0].reason == "capacity"


async def test_repeating_the_same_disposition_writes_nothing_new(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    first = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    again = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    assert again is first
    assert again.resolved_at == first.resolved_at


# --- a move is a real write (#207) -------------------------------------------


async def test_moved_without_a_destination_does_not_reschedule(db, sample_user):
    """Android's check-back shape: record the outcome, leave the item alone."""
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    before = (block.starts_at, block.ends_at, block.status)

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="moved",
        reason="capacity",
        day=TODAY,
    )

    assert (block.starts_at, block.ends_at, block.status) == before
    assert disposition.destination is None
    assert disposition.resolution_day == TODAY


async def test_moving_a_one_off_block_updates_its_time_and_day(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    tomorrow_at_11 = _local(TODAY + timedelta(days=1), 11)

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": tomorrow_at_11,
            "ends_at": tomorrow_at_11 + timedelta(minutes=45),
        },
    )

    assert block.starts_at == tomorrow_at_11.astimezone(UTC).replace(tzinfo=None)
    assert block.ends_at == (tomorrow_at_11 + timedelta(minutes=45)).astimezone(UTC).replace(
        tzinfo=None
    )
    assert disposition.destination == {
        "ref_type": "time_block",
        "starts_at": "2026-10-21T11:00:00",
        "ends_at": "2026-10-21T11:45:00",
        "scope": None,
    }
    # It left the source day and is an ordinary planned item on the new one.
    assert block.id not in {item.ref_id for item in await list_day_items(db, sample_user.id, TODAY)}
    moved_to = await list_day_items(db, sample_user.id, TODAY + timedelta(days=1))
    assert [(item.ref_id, item.status) for item in moved_to] == [(block.id, "planned")]
    assert moved_to[0].disposition is None
    unresolved = await unresolved_day_items(db, sample_user.id, TODAY + timedelta(days=1))
    assert [item.ref_id for item in unresolved] == [block.id]


async def test_moving_a_missed_block_makes_it_plan_again(db, sample_user):
    block = _block(sample_user.id, status="missed")
    db.add(block)
    await db.flush()

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": _local(TODAY, 13),
            "ends_at": _local(TODAY, 14),
        },
    )

    assert block.status == "planned"


def _recurrence_daily() -> dict:
    return {
        "freq": "weekly",
        "interval": 1,
        "weekdays": list(range(7)),
        "month_day": None,
        "until": None,
        "count": None,
    }


async def _daily_series(db, user_id: str) -> None:
    from app.domains.planner.recurrence import ensure_series_materialized
    from app.domains.planner.service import create_slot

    await create_slot(
        db,
        user_id,
        {
            "block_type": "focus",
            "title": "Morning writing",
            "source": "manual",
            "starts_at": _local(TODAY, 9),
            "ends_at": _local(TODAY, 10),
            "recurrence": _recurrence_daily(),
        },
    )
    await ensure_series_materialized(db, user_id, TODAY + timedelta(days=2))
    await db.flush()


async def test_moving_a_recurring_block_this_scope_detaches_one_occurrence(db, sample_user):
    from app.domains.planner.service import list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]
    tomorrow_block = (await list_slots_for_day(db, sample_user.id, TODAY + timedelta(days=1)))[0]
    series_id = today_block.series_id

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": _local(TODAY + timedelta(days=2), 15),
            "ends_at": _local(TODAY + timedelta(days=2), 16),
            "scope": "this",
        },
    )

    assert today_block.series_id is None
    assert today_block.starts_at == _local(TODAY + timedelta(days=2), 15).astimezone(UTC).replace(
        tzinfo=None
    )
    # The rest of the series is untouched.
    assert tomorrow_block.series_id == series_id
    assert tomorrow_block.starts_at == _local(TODAY + timedelta(days=1), 9).astimezone(UTC).replace(
        tzinfo=None
    )


async def test_moving_a_recurring_block_following_scope_splits_the_series(db, sample_user):
    from app.domains.planner.service import get_slot, list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]
    old_series_id = today_block.series_id

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": _local(TODAY, 15),
            "ends_at": _local(TODAY, 16),
            "scope": "following",
        },
    )

    moved = (await list_slots_for_day(db, sample_user.id, TODAY))[0]
    assert moved.starts_at == _local(TODAY, 15).astimezone(UTC).replace(tzinfo=None)
    assert moved.series_id != old_series_id
    later = (await list_slots_for_day(db, sample_user.id, TODAY + timedelta(days=1)))[0]
    assert later.starts_at == _local(TODAY + timedelta(days=1), 15).astimezone(UTC).replace(
        tzinfo=None
    )
    assert later.series_id == moved.series_id
    # The old series stopped before this occurrence.
    series = await get_slot(db, sample_user.id, moved.id)
    assert series is not None


async def test_moving_a_recurring_block_all_scope_retimes_the_series(db, sample_user):
    from app.domains.planner.service import list_slots_for_day

    await _daily_series(db, sample_user.id)
    today_block = (await list_slots_for_day(db, sample_user.id, TODAY))[0]

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=today_block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": _local(TODAY, 15),
            "ends_at": _local(TODAY, 16),
            "scope": "all",
        },
    )

    assert (await list_slots_for_day(db, sample_user.id, TODAY))[0].starts_at == _local(
        TODAY, 15
    ).astimezone(UTC).replace(tzinfo=None)
    assert (await list_slots_for_day(db, sample_user.id, TODAY + timedelta(days=1)))[
        0
    ].starts_at == _local(TODAY + timedelta(days=1), 15).astimezone(UTC).replace(tzinfo=None)


async def test_a_one_off_block_cannot_claim_a_series_scope(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="repeating series"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="moved",
            reason=None,
            day=TODAY,
            destination={
                "starts_at": _local(TODAY, 15),
                "ends_at": _local(TODAY, 16),
                "scope": "all",
            },
        )


async def test_moving_a_task_schedules_it(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason="capacity",
        day=TODAY,
        destination={
            "scheduled_date": (TODAY + timedelta(days=1)).isoformat(),
            "scheduled_time": "07:45",
        },
    )

    assert task.scheduled_date == TODAY + timedelta(days=1)
    assert task.scheduled_time == time(7, 45)
    assert task.status == "scheduled"
    assert disposition.destination == {
        "ref_type": "task",
        "scheduled_date": (TODAY + timedelta(days=1)).isoformat(),
        "scheduled_time": "07:45",
        "backlog": False,
    }


async def test_moving_a_task_to_the_backlog_unschedules_it(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason="context-changed",
        day=TODAY,
        destination={"backlog": True},
    )

    assert task.scheduled_date is None
    assert task.scheduled_time is None
    assert task.status == "confirmed"
    assert [
        item for item in await list_day_items(db, sample_user.id, TODAY) if item.ref_id == task.id
    ] == []


async def test_a_moved_task_is_unresolved_on_its_destination_day(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()
    tomorrow = TODAY + timedelta(days=1)

    await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={"scheduled_date": tomorrow.isoformat()},
    )

    assert [item.ref_id for item in await list_day_items(db, sample_user.id, TODAY)] == []
    destination_items = await list_day_items(db, sample_user.id, tomorrow)
    assert [item.ref_id for item in destination_items] == [task.id]
    assert destination_items[0].disposition is None
    assert [item.ref_id for item in await unresolved_day_items(db, sample_user.id, tomorrow)] == [
        task.id
    ]


async def test_a_second_move_updates_the_destination_and_keeps_one_row(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()
    tomorrow = TODAY + timedelta(days=1)
    day_after = TODAY + timedelta(days=2)

    first = await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason="capacity",
        day=TODAY,
        destination={"scheduled_date": tomorrow.isoformat()},
    )
    second = await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason="capacity",
        day=TODAY,
        destination={"scheduled_date": day_after.isoformat()},
    )

    assert first.id == second.id
    assert len(await _dispositions(db, sample_user.id)) == 1
    assert second.destination is not None
    assert second.destination["scheduled_date"] == day_after.isoformat()
    assert task.scheduled_date == day_after


async def test_repeating_the_same_move_writes_nothing_new(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()
    tomorrow = TODAY + timedelta(days=1)
    destination = {"scheduled_date": tomorrow.isoformat()}

    first = await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination=destination,
    )
    again = await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination=destination,
    )

    assert again is first
    assert task.deferred_count == 0


async def test_done_on_a_missed_block_writes_done(db, sample_user):
    block = _block(sample_user.id, status="missed")
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason=None
    )

    assert block.status == "done"
    assert disposition.status == "done"
    item = (await list_day_items(db, sample_user.id, TODAY))[0]
    assert item.status == "done"


async def test_dropping_a_task_skips_it_and_removes_it_from_the_day(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    await set_disposition(
        db,
        sample_user.id,
        ref_type="task",
        ref_id=task.id,
        status="dropped",
        reason="no-longer-matters",
        day=TODAY,
    )

    assert task.status == "skipped"
    assert [item.ref_id for item in await list_day_items(db, sample_user.id, TODAY)] == []


async def test_dropping_an_already_missed_block_ends_it(db, sample_user):
    """A legacy `missed` row is ended by the cancel gesture like any other block."""
    block = _block(sample_user.id, status="missed")
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason="context-changed",
        day=TODAY,
    )

    assert block.status == "cancelled"
    assert disposition.status == "dropped"


async def test_a_disposition_declares_its_resolution_day_even_without_a_day(db, sample_user):
    from app.core.effects import current_effects, drain_effects

    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    drain_effects()

    disposition = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason=None
    )

    assert disposition.resolution_day == TODAY
    assert "coaching" in current_effects()
    assert f"dayPlan:{TODAY.isoformat()}" in current_effects()
    drain_effects()


async def test_time_alone_never_resolves_a_planned_block(db, sample_user):
    """No sweep: a planned block whose end passed stays planned until a gesture."""
    block = _block(sample_user.id, day=YESTERDAY, hour=9)
    db.add(block)
    await db.flush()

    await db.refresh(block)

    assert block.status == "planned"
    assert await _dispositions(db, sample_user.id) == []
    assert [item.ref_id for item in await unresolved_day_items(db, sample_user.id, YESTERDAY)] == [
        block.id
    ]


# --- the unresolved set ------------------------------------------------------


async def test_unresolved_excludes_disposed_and_done_items(db, sample_user):
    done_block = _block(sample_user.id, hour=9, status="done", title="Done block")
    disposed = _block(sample_user.id, hour=11, status="missed", title="Disposed block")
    open_task = _task(sample_user.id, title="Still open")
    done_task = _task(sample_user.id, status="done", title="Already done")
    db.add_all([done_block, disposed, open_task, done_task])
    await db.flush()
    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=disposed.id,
        status="moved",
        reason="capacity",
    )

    unresolved = await unresolved_day_items(db, sample_user.id, TODAY)

    assert [item.ref_id for item in unresolved] == [open_task.id]
    assert done_block.id not in {item.ref_id for item in unresolved}


# --- plan vs actual ----------------------------------------------------------


async def test_plan_vs_actual_reports_planned_and_away_minutes(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db, sample_user.id, {TODAY: [(_local(TODAY, 9, 10), _local(TODAY, 9, 32))]}
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 45
    assert report.away_minutes == 22
    assert report.away_of_planned_label == "away 22 of 45"
    assert report.planned_items == 1
    assert report.unresolved_items == 1
    assert "focused" not in report.away_of_planned_label.lower()
    assert "attention" not in report.away_of_planned_label.lower()


async def test_away_is_zero_when_the_calendar_is_unknown(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 45
    assert report.away_minutes == 0
    assert report.away_of_planned_label == "away 0 of 45"


async def test_away_counts_outside_meetings_not_only_inside_them(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db,
        sample_user.id,
        {
            TODAY: [
                (_local(TODAY, 8, 30), _local(TODAY, 9, 15)),
                (_local(TODAY, 10, 0), _local(TODAY, 10, 30)),
            ]
        },
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    # Only 15 minutes of the 8:30 meeting fall inside the 9:00–9:45 block.
    assert report.away_minutes == 15


async def test_overlapping_meetings_are_not_double_counted(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db,
        sample_user.id,
        {
            TODAY: [
                (_local(TODAY, 9), _local(TODAY, 9, 15)),
                (_local(TODAY, 9, 10), _local(TODAY, 9, 20)),
            ]
        },
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.away_minutes == 20


async def test_cancelled_blocks_are_not_planned_minutes(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45, status="cancelled"))
    db.add(_block(sample_user.id, hour=11, minutes=30))

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 30
    assert report.planned_items == 1


async def test_done_items_are_counted_as_done(db, sample_user):
    block = _block(sample_user.id, status="done")
    db.add(block)
    await db.flush()
    await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.done_items == 1
    assert report.unresolved_items == 0
