"""The Assistant can place a one-off task at a local time (T5, #295).

``CreateTaskInput`` accepts ``scheduled_time`` so a reminder can be anchored to a
remembered fact's next occurrence ("remind me ... when she comes"). The tasks
domain already derives ``task_reminder`` from ``scheduled_date`` +
``scheduled_time``; these tests pin the capability-level wire-through, the one-off
shape (no series), and the armed reminder.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput
from app.domains.notifications.models import Notification
from app.domains.tasks.service import get_task

TZ = ZoneInfo("Asia/Kolkata")


def _future_local_date(days: int = 1) -> date:
    return datetime.now(UTC).astimezone(TZ).date() + timedelta(days=days)


@pytest.mark.asyncio
async def test_create_capability_accepts_scheduled_time_and_arms_the_reminder(db, sample_user):
    capability = build_default_registry().get("tasks.create")
    day = _future_local_date()
    when = time(10, 0)

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=day),
        CreateTaskInput(
            title="Ask the maid to do the bathrooms",
            scheduled_date=day,
            scheduled_time=when,
        ),
    )

    task = await get_task(db, sample_user.id, result.output["task_id"])
    assert task.scheduled_date == day
    assert task.scheduled_time == when

    rows = list((await db.execute(select(Notification))).scalars().all())
    assert [(row.kind, row.status) for row in rows] == [("task_reminder", "pending")]
    expected = datetime.combine(day, when, tzinfo=TZ).astimezone(UTC)
    assert rows[0].send_at.replace(tzinfo=UTC) == expected


@pytest.mark.asyncio
async def test_create_capability_with_time_stays_a_one_off_task(db, sample_user):
    """A dated + timed create is an ordinary task, never a recurring series."""
    capability = build_default_registry().get("tasks.create")
    day = _future_local_date()

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=day),
        CreateTaskInput(
            title="Ask the maid to do the balcony",
            scheduled_date=day,
            scheduled_time=time(10, 0),
        ),
    )

    task = await get_task(db, sample_user.id, result.output["task_id"])
    assert task is not None
    assert task.series_id is None


def test_create_task_input_parses_scheduled_time():
    parsed = CreateTaskInput(
        title="Ask the maid to do the dishes",
        scheduled_date=date(2026, 10, 28),
        scheduled_time="10:00",  # type: ignore[arg-type]
    )
    assert parsed.scheduled_time == time(10, 0)
