from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

TZ = ZoneInfo("Asia/Kolkata")


def _future_local_date(days: int = 1) -> date:
    return datetime.now(UTC).astimezone(TZ).date() + timedelta(days=days)


async def _confirmed_task(db, user_id, **kwargs):
    from app.domains.tasks.service import create_task

    return await create_task(db, user_id, {"title": "Write brief", "status": "confirmed", **kwargs})


async def _notifications(db):
    from app.domains.notifications.models import Notification

    return list((await db.execute(select(Notification))).scalars().all())


@pytest.mark.asyncio
async def test_scheduled_time_creates_reminder_at_local_time(db, sample_user):
    from app.domains.tasks.service import schedule_task

    task = await _confirmed_task(db, sample_user.id)
    when = time(15, 30)

    await schedule_task(db, task, _future_local_date(), when)

    rows = await _notifications(db)
    assert [(row.kind, row.status) for row in rows] == [("task_reminder", "pending")]
    expected = datetime.combine(task.scheduled_date, when, tzinfo=TZ).astimezone(UTC)
    assert rows[0].send_at.replace(tzinfo=UTC) == expected
    assert rows[0].payload == {"title": "Write brief", "body": "Your scheduled task starts now."}
    assert rows[0].deep_link == f"/tasks?task_id={task.id}"
    assert rows[0].ref_id == task.id


@pytest.mark.asyncio
async def test_due_date_without_time_creates_morning_nudge(db, sample_user):
    from app.domains.tasks.service import create_task

    due = _future_local_date(2)
    await create_task(
        db,
        sample_user.id,
        {"title": "File taxes", "status": "confirmed", "due_date": due},
    )

    rows = await _notifications(db)
    assert [(row.kind, row.status) for row in rows] == [("task_due", "pending")]
    expected = datetime.combine(due, time(9, 0), tzinfo=TZ).astimezone(UTC)
    assert rows[0].send_at.replace(tzinfo=UTC) == expected
    assert rows[0].payload == {"title": "File taxes", "body": "This task is due today."}


@pytest.mark.asyncio
async def test_scheduled_time_takes_precedence_over_due_date(db, sample_user):
    from app.domains.tasks.service import create_task

    await create_task(
        db,
        sample_user.id,
        {
            "title": "Call plumber",
            "status": "confirmed",
            "due_date": _future_local_date(2),
            "scheduled_date": _future_local_date(),
            "scheduled_time": time(11, 0),
        },
    )

    rows = await _notifications(db)
    assert [row.kind for row in rows] == ["task_reminder"]


@pytest.mark.asyncio
async def test_reschedule_updates_existing_reminder(db, sample_user):
    from app.domains.tasks.service import schedule_task

    task = await _confirmed_task(db, sample_user.id)
    await schedule_task(db, task, _future_local_date(), time(9, 0))
    first = (await _notifications(db))[0]

    await schedule_task(db, task, _future_local_date(3), time(9, 0))

    rows = await _notifications(db)
    assert len(rows) == 1
    assert rows[0].id == first.id
    expected = datetime.combine(task.scheduled_date, time(9, 0), tzinfo=TZ).astimezone(UTC)
    assert rows[0].send_at.replace(tzinfo=UTC) == expected


@pytest.mark.asyncio
async def test_completing_task_cancels_reminder(db, sample_user):
    from app.domains.tasks.service import complete_task, schedule_task

    task = await _confirmed_task(db, sample_user.id)
    await schedule_task(db, task, _future_local_date(), time(9, 0))

    await complete_task(db, task)

    assert [row.status for row in await _notifications(db)] == ["cancelled"]


@pytest.mark.asyncio
async def test_unschedule_via_defer_clears_reminder(db, sample_user):
    from app.domains.tasks.service import defer_task, schedule_task

    task = await _confirmed_task(db, sample_user.id)
    await schedule_task(db, task, _future_local_date(), time(9, 0))

    await defer_task(db, task, new_date=None)

    assert [row.status for row in await _notifications(db)] == ["cancelled"]


@pytest.mark.asyncio
async def test_delete_task_cancels_reminder(db, sample_user):
    from app.domains.tasks.service import delete_task, schedule_task

    task = await _confirmed_task(db, sample_user.id)
    await schedule_task(db, task, _future_local_date(), time(9, 0))

    await delete_task(db, task)

    assert [row.status for row in await _notifications(db)] == ["cancelled"]


@pytest.mark.asyncio
async def test_past_scheduled_time_creates_no_reminder(db, sample_user):
    from app.domains.tasks.service import schedule_task

    task = await _confirmed_task(db, sample_user.id)
    past = datetime.now(UTC).astimezone(TZ) - timedelta(days=1)

    await schedule_task(db, task, past.date(), past.time().replace(microsecond=0))

    assert await _notifications(db) == []


@pytest.mark.asyncio
async def test_pending_review_task_gets_no_reminder(db, sample_user):
    from app.domains.tasks.service import create_task

    await create_task(
        db,
        sample_user.id,
        {"title": "Maybe", "status": "pending_review", "due_date": _future_local_date(2)},
    )

    assert await _notifications(db) == []
