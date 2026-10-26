"""T1 (#262): the goal-week commitments read.

These tests pin the counting contract the Goals card and the Progress day
detail consume: one week (Monday-anchored local dates), one row per planned day,
states derived from rows for the past and from the rule for the future.
"""

from datetime import UTC, date, datetime, timedelta

from app.core.auth.service import create_token
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.goals.aggregation import list_goal_commitments
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task, TaskSeries

# A fixed mid-week Thursday, so the week always has elapsed and future days.
TODAY = date(2026, 10, 22)  # Thursday
WEEK_START = date(2026, 10, 19)  # Monday
WEEK_END = date(2026, 10, 26)  # exclusive

WEEK = [WEEK_START + timedelta(days=i) for i in range(7)]


async def _series(db, user_id, **fields) -> TaskSeries:
    defaults = {
        "user_id": user_id,
        "title": "Study 1 lecture",
        "freq": "daily",
        "interval": 1,
        "start_date": date(2026, 9, 1),
        "goal_id": "goal-1",
    }
    defaults.update(fields)
    series = TaskSeries(**defaults)
    db.add(series)
    await db.flush()
    return series


async def _row(db, user_id, series, day, status="scheduled", **fields) -> Task:
    task = Task(
        user_id=user_id,
        title=series.title,
        status=status,
        scheduled_date=day,
        series_id=series.id,
        **fields,
    )
    db.add(task)
    await db.flush()
    return task


async def _read(db, user_id, goal_ids=("goal-1",)):
    return await list_goal_commitments(
        db,
        user_id,
        list(goal_ids),
        week_start=WEEK_START,
        week_end=WEEK_END,
        today=TODAY,
    )


def _states(entry) -> list[str]:
    return [state["state"] for state in entry["states"]]


def _state_on(entry, day: date) -> str:
    return next(s["state"] for s in entry["states"] if s["date"] == day.isoformat())


async def test_daily_states_cover_done_skipped_missed_open_and_future(db, sample_user):
    user = sample_user
    series = await _series(db, user.id)
    await _row(
        db,
        user.id,
        series,
        WEEK[0],
        status="done",
        completed_at=datetime(2026, 10, 19, 8, tzinfo=UTC),
    )
    await _row(db, user.id, series, WEEK[1], status="skipped")
    await _row(
        db, user.id, series, WEEK[2], status="skipped", auto_skipped_at=datetime(2026, 10, 24, 9)
    )
    await _row(db, user.id, series, WEEK[3], status="scheduled")

    [entry] = await _read(db, user.id)

    assert entry["title"] == "Study 1 lecture"
    assert entry["cadence"] == "Daily"
    assert entry["since"] == "2026-09-01"
    assert entry["stopped_at"] is None
    assert _states(entry) == ["done", "skipped", "missed", "open", "planned", "planned", "planned"]
    assert entry["done_this_week"] == 1
    assert entry["planned_this_week"] == 7
    # Still actionable: today's open row + the three future planned days.
    assert entry["left_this_week"] == 4


async def test_late_tick_inside_grace_buckets_on_its_planned_day(db, sample_user):
    user = sample_user
    series = await _series(db, user.id)
    await _row(
        db,
        user.id,
        series,
        WEEK[1],  # Tuesday
        status="done",
        completed_at=datetime(2026, 10, 22, 10, tzinfo=UTC),  # ticked Thursday
    )

    [entry] = await _read(db, user.id)

    assert _state_on(entry, WEEK[1]) == "done"
    assert entry["done_this_week"] == 1


async def test_soft_deleted_day_is_not_part_of_the_plan(db, sample_user):
    user = sample_user
    series = await _series(db, user.id)
    await _row(
        db,
        user.id,
        series,
        WEEK[0],
        status="done",
        completed_at=datetime(2026, 10, 19, 8, tzinfo=UTC),
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[1],
        status="done",
        completed_at=datetime(2026, 10, 20, 8, tzinfo=UTC),
    )
    await _row(
        db, user.id, series, WEEK[2], status="scheduled", deleted_at=datetime(2026, 10, 21, 8)
    )

    [entry] = await _read(db, user.id)

    assert _state_on(entry, WEEK[2]) == "not_planned"
    assert entry["planned_this_week"] == 6  # Wed removed; Thu–Sun still planned
    assert entry["done_this_week"] == 2


async def test_deleted_today_and_future_days_are_not_re_derived_as_planned(db, sample_user):
    """A soft-deleted occurrence dated today or later must not come back as planned.

    The rule would otherwise re-invent the day: the user removed today's
    occurrence ("this day only"), yet the card still rang today and counted it
    as left.
    """
    user = sample_user
    series = await _series(db, user.id)
    await _row(
        db,
        user.id,
        series,
        WEEK[1],
        status="done",
        completed_at=datetime(2026, 10, 20, 8, tzinfo=UTC),
    )
    await _row(
        db, user.id, series, WEEK[3], status="scheduled", deleted_at=datetime(2026, 10, 22, 8)
    )
    await _row(
        db, user.id, series, WEEK[5], status="scheduled", deleted_at=datetime(2026, 10, 22, 8)
    )

    [entry] = await _read(db, user.id)

    assert _state_on(entry, WEEK[3]) == "not_planned"
    assert _state_on(entry, WEEK[5]) == "not_planned"
    # Tue done + Fri and Sun still to come; Mon is past and Thu/Sat are removed.
    assert entry["planned_this_week"] == 3
    assert entry["done_this_week"] == 1
    assert entry["left_this_week"] == 2


async def test_weekly_rule_only_plans_its_weekdays(db, sample_user):
    user = sample_user
    series = await _series(
        db, user.id, freq="weekly", dow_mask="M-W-F--", start_date=date(2026, 9, 7)
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[0],
        status="done",
        completed_at=datetime(2026, 10, 19, 8, tzinfo=UTC),
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[2],
        status="done",
        completed_at=datetime(2026, 10, 21, 8, tzinfo=UTC),
    )

    [entry] = await _read(db, user.id)

    assert entry["cadence"] == "Mon, Wed, Fri"
    assert _states(entry) == [
        "done",
        "not_planned",
        "done",
        "not_planned",
        "planned",
        "not_planned",
        "not_planned",
    ]
    assert entry["planned_this_week"] == 3
    assert entry["left_this_week"] == 1


async def test_series_started_mid_week_has_no_plan_before_it_began(db, sample_user):
    user = sample_user
    series = await _series(db, user.id, start_date=WEEK[2])  # Wednesday
    await _row(
        db,
        user.id,
        series,
        WEEK[2],
        status="done",
        completed_at=datetime(2026, 10, 21, 8, tzinfo=UTC),
    )
    await _row(db, user.id, series, WEEK[3], status="scheduled")

    [entry] = await _read(db, user.id)

    assert _states(entry) == [
        "not_planned",
        "not_planned",
        "done",
        "open",
        "planned",
        "planned",
        "planned",
    ]
    assert entry["planned_this_week"] == 5
    assert entry["left_this_week"] == 4


async def test_stopped_series_has_no_future_expectation(db, sample_user):
    user = sample_user
    series = await _series(
        db,
        user.id,
        ended_at=datetime(2026, 10, 21, 12),  # naive UTC, local date 21 Oct
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[0],
        status="done",
        completed_at=datetime(2026, 10, 19, 8, tzinfo=UTC),
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[1],
        status="done",
        completed_at=datetime(2026, 10, 20, 8, tzinfo=UTC),
    )

    [entry] = await _read(db, user.id)

    assert entry["stopped_at"] == "2026-10-21"
    assert _state_on(entry, WEEK[4]) == "not_planned"  # Friday after the stop
    assert entry["planned_this_week"] == 2
    assert entry["left_this_week"] == 0


async def test_until_bound_bounds_the_future_dates(db, sample_user):
    user = sample_user
    series = await _series(db, user.id, until=WEEK[1])  # last planned day Tuesday
    await _row(
        db,
        user.id,
        series,
        WEEK[0],
        status="done",
        completed_at=datetime(2026, 10, 19, 8, tzinfo=UTC),
    )
    await _row(
        db,
        user.id,
        series,
        WEEK[1],
        status="done",
        completed_at=datetime(2026, 10, 20, 8, tzinfo=UTC),
    )

    [entry] = await _read(db, user.id)

    assert _states(entry) == [
        "done",
        "done",
        "not_planned",
        "not_planned",
        "not_planned",
        "not_planned",
        "not_planned",
    ]
    assert entry["planned_this_week"] == 2
    assert entry["left_this_week"] == 0


async def test_ended_at_is_bucketed_in_the_users_local_timezone(db, sample_user):
    user = sample_user
    user.timezone = "Asia/Kolkata"
    await db.flush()
    # 20:00 UTC on 21 Oct is 01:30 local on 22 Oct — so Thursday is still planned,
    # Friday is not.
    await _series(db, user.id, ended_at=datetime(2026, 10, 21, 20))

    [entry] = await _read(db, user.id)

    assert entry["stopped_at"] == "2026-10-22"
    assert _state_on(entry, WEEK[3]) == "planned"
    assert _state_on(entry, WEEK[4]) == "not_planned"


async def test_foreign_goals_and_empty_ids_contribute_nothing(db, sample_user):
    user = sample_user
    await _series(db, user.id, goal_id="goal-1")

    assert await _read(db, user.id, goal_ids=()) == []
    assert await _read(db, user.id, goal_ids=("another-goal",)) == []


async def test_other_users_series_are_invisible(db, sample_user):
    user = sample_user
    other = await _series(db, user.id, goal_id="goal-1")
    # Same goal id but a different user must not leak.
    from app.core.models import User

    stranger = User(email="stranger@example.com", password_hash="x", name="S")
    db.add(stranger)
    await db.flush()
    await _series(db, stranger.id, goal_id="goal-1")

    [entry] = await _read(db, user.id)

    assert entry["series_id"] == other.id


async def test_goals_list_route_carries_the_week_commitments(db, client, sample_user):
    """The Goals page reads the REST list, so the week read rides that payload too."""
    user = sample_user
    goal = Goal(user_id=user.id, name="Learn RL", category="learning", description="", why="")
    db.add(goal)
    await db.flush()

    today_d = await today_helper(db, user.id)
    week_start, _ = week_span(today_d)
    series = await _series(db, user.id, goal_id=goal.id, start_date=week_start)
    await _row(db, user.id, series, today_d, status="done", completed_at=datetime.now(UTC))

    response = await client.get(
        "/api/goals", headers={"Authorization": f"Bearer {create_token(user.id)}"}
    )

    assert response.status_code == 200, response.text
    entry = next(item for item in response.json() if item["id"] == goal.id)
    [commitment] = entry["commitments"]
    assert commitment["series_id"] == series.id
    assert commitment["done_this_week"] == 1
    assert len(commitment["states"]) == 7
