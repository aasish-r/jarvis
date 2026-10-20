"""UTC+05:30 regression tests for the reads #201 added to the clock seam.

Every site here used to bucket a stored UTC instant by ``.date()`` or compare a
datetime column against a date string. The tests pin the local day from the
user's side of midnight, which is the only assertion that can catch the defect:
at 20:00 UTC it is already tomorrow in Asia/Kolkata.
"""

from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.ai.day_planner import _format_scheduled_blocks
from app.core.time import today as user_today
from app.domains.goals.aggregation import list_open_goals
from app.domains.planner import service as planner_service
from app.domains.progress.service import _goal_response, build_transformation_calendar
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")


async def _kolkata_user(db):
    from app.core.models import User

    user = User(email="tz201@example.com", password_hash="x", name="TZ", timezone="Asia/Kolkata")
    db.add(user)
    await db.flush()
    return user


async def _goal(db, user_id: str):
    from app.domains.goals.models import Goal

    goal = Goal(user_id=user_id, name="Run a half", description="d", category="body")
    db.add(goal)
    await db.flush()
    return goal


def test_the_server_is_past_local_midnight():
    """Guard the fixture's premise: 20:00 UTC is 01:30 tomorrow in Kolkata."""
    instant = datetime(2026, 10, 20, 20, 0, tzinfo=UTC)
    assert instant.date() == date(2026, 10, 20)
    assert instant.astimezone(IST).date() == date(2026, 10, 21)


async def test_goal_start_date_uses_the_local_day(db):
    user = await _kolkata_user(db)
    goal = await _goal(db, user.id)
    goal.created_at = datetime(2026, 10, 20, 20, 0)

    assert _goal_response(goal, IST).start_date == date(2026, 10, 21)


async def test_completed_task_buckets_on_the_local_day(db):
    user = await _kolkata_user(db)
    goal = await _goal(db, user.id)
    local_today = await user_today(db, user.id)
    # 20:00 UTC on the previous UTC date is 01:30 on `local_today` in Kolkata.
    task = Task(
        user_id=user.id,
        title="Morning run",
        status="done",
        completed_at=datetime.combine(local_today - timedelta(days=1), time(20, 0)),
        goal_id=goal.id,
    )
    db.add(task)
    await db.flush()

    calendar = await build_transformation_calendar(
        db,
        user.id,
        goal=goal,
        start=local_today - timedelta(days=2),
        end=local_today,
    )

    by_day = {day.date: day for day in calendar.days}
    assert by_day[local_today - timedelta(days=1)].quality.goal_evidence is False
    assert by_day[local_today].quality.goal_evidence is True


async def test_slot_mirrors_the_local_scheduled_date(db):
    user = await _kolkata_user(db)
    local_today = await user_today(db, user.id)
    task = Task(user_id=user.id, title="Deep work", status="confirmed")
    db.add(task)
    await db.flush()

    starts = datetime.combine(local_today - timedelta(days=1), time(19, 0), tzinfo=UTC)
    block = await planner_service.create_slot(
        db,
        user.id,
        {
            "title": "Deep work",
            "block_type": "focus",
            "life_area": "work",
            "source": "manual",
            "starts_at": starts,  # 00:30 IST on local_today
            "ends_at": starts + timedelta(hours=1),
            "task_ids": [task.id],
        },
    )

    await db.refresh(task)
    assert block.starts_at.date() == starts.date()  # stored UTC
    assert task.scheduled_date == local_today  # the user's day


async def test_task_effort_window_uses_instants_not_date_strings(db):
    user = await _kolkata_user(db)
    goal = await _goal(db, user.id)
    # 20:00 UTC yesterday is 01:30 local today, so it is inside the last 7 days.
    local_today = await user_today(db, user.id)
    task = Task(
        user_id=user.id,
        title="Admin",
        status="confirmed",
        goal_id=goal.id,
        created_at=datetime.combine(local_today - timedelta(days=1), time(20, 0)),
    )
    db.add(task)
    await db.flush()

    goals = await list_open_goals(db, user.id)

    assert next(item for item in goals if item["id"] == goal.id)["effort_this_week"] == 1


def test_day_planner_renders_the_local_wall_clock():
    block = SimpleNamespace(
        id="block-1",
        title="Deep work",
        block_type="focus",
        starts_at=datetime(2026, 10, 20, 19, 0, tzinfo=UTC),  # 00:30 IST
        ends_at=datetime(2026, 10, 20, 20, 0, tzinfo=UTC),
        tasks=[],
        effort_category=None,
        life_area="work",
    )

    text = _format_scheduled_blocks([block], IST)

    assert "00:30" in text
    assert "19:00" not in text


def test_gcal_helpers_are_the_clock_seam():
    from app.core import time as clock
    from app.domains.gcal import busy

    instant = datetime(2026, 10, 20, 19, 0, tzinfo=UTC)
    assert busy.to_naive_utc(instant) == clock.to_naive_utc(instant)
    assert busy.utc_naive_to_local(instant.replace(tzinfo=None), IST) == clock.to_local(
        instant.replace(tzinfo=None), IST
    )
    assert busy.local_day_window_utc(IST, date(2026, 10, 21)) == (
        clock.local_day_window_utc(IST, date(2026, 10, 21))
    )
