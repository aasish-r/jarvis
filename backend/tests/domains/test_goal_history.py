"""#554 T2: the goal-history read (``GET /api/progress/goal-history``).

History answers "what was done for this goal, day by day" from rows the other
modules own: habits through the commitments counting contract, one-off tasks by
the local date of ``completed_at``, notes straight from the goal's progress log.
"""

from datetime import date, datetime, time, timedelta

from app.core.auth.service import create_token
from app.core.models import User
from app.core.time import today as today_helper
from app.domains.goals.models import Goal, GoalProgress
from app.domains.tasks.models import Task, TaskSeries


def _headers(user) -> dict:
    return {"Authorization": f"Bearer {create_token(user.id)}"}


async def _goal(db, user_id, name="Run a 10k", parent_id=None, status="active") -> Goal:
    goal = Goal(
        user_id=user_id,
        name=name,
        category="body",
        description="",
        why="",
        status=status,
        parent_goal_id=parent_id,
    )
    db.add(goal)
    await db.flush()
    return goal


async def _habit(db, user_id, goal, *, title="Stretch", start: date, **fields) -> TaskSeries:
    fields = {"freq": "daily", "interval": 1, **fields}
    series = TaskSeries(user_id=user_id, title=title, start_date=start, goal_id=goal.id, **fields)
    db.add(series)
    await db.flush()
    return series


async def _habit_row(db, user_id, series, day, *, status="done", completed_at=None, **fields):
    task = Task(
        user_id=user_id,
        title=series.title,
        status=status,
        scheduled_date=day,
        series_id=series.id,
        completed_at=completed_at
        or (datetime.combine(day, time(9, 0)) if status == "done" else None),
        **fields,
    )
    db.add(task)
    await db.flush()
    return task


async def _one_off(db, user_id, goal, *, title, completed_at, status="done") -> Task:
    task = Task(
        user_id=user_id, title=title, status=status, goal_id=goal.id, completed_at=completed_at
    )
    db.add(task)
    await db.flush()
    return task


async def _note(db, user_id, goal, day, text, sentiment=4) -> GoalProgress:
    row = GoalProgress(user_id=user_id, goal_id=goal.id, note=text, sentiment=sentiment, date=day)
    db.add(row)
    await db.flush()
    return row


async def _history(client, user, goal, start=None, end=None):
    params = {"goal_id": goal.id}
    if start is not None:
        params["start"] = start.isoformat()
    if end is not None:
        params["end"] = end.isoformat()
    return await client.get("/api/progress/goal-history", params=params, headers=_headers(user))


def _by_date(body) -> dict[str, list[dict]]:
    return {day["date"]: day["done"] for day in body["days"]}


async def test_parent_history_rolls_up_a_sub_goals_done_task_and_note(db, client, sample_user):
    user = sample_user
    today = await today_helper(db, user.id)
    parent = await _goal(db, user.id)
    child = await _goal(db, user.id, "Long runs", parent_id=parent.id, status="paused")
    grandchild = await _goal(db, user.id, "Trail runs", parent_id=child.id, status="completed")
    stranger = await _goal(db, user.id, "Learn chess")
    await _one_off(
        db,
        user.id,
        child,
        title="Book the race",
        completed_at=datetime.combine(today, time(12, 0)),
    )
    await _one_off(
        db,
        user.id,
        grandchild,
        title="Buy trail shoes",
        completed_at=datetime.combine(today, time(12, 0)),
    )
    await _one_off(
        db, user.id, stranger, title="Buy a board", completed_at=datetime.combine(today, time(12))
    )
    await _note(db, user.id, child, today, "Long run felt easy")
    await _note(db, user.id, stranger, today, "Not mine")

    response = await _history(client, user, parent, today - timedelta(days=1), today)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["goal_id"] == parent.id
    done = _by_date(body)[today.isoformat()]
    assert {(i["kind"], i["title"], i["goal_name"]) for i in done} == {
        ("task", "Book the race", "Long runs"),
        ("task", "Buy trail shoes", "Trail runs"),
    }
    assert all(i["task_id"] and i["series_id"] is None for i in done)
    assert [(n["goal_name"], n["note"]) for n in body["notes"]] == [
        ("Long runs", "Long run felt easy")
    ]
    # A sub-goal's own history does not pull in its parent.
    sub = (await _history(client, user, child, today, today)).json()
    assert sorted(i["title"] for i in _by_date(sub)[today.isoformat()]) == [
        "Book the race",
        "Buy trail shoes",
    ]


async def test_habit_done_by_the_commitments_contract_with_a_late_tick_and_a_quota(
    db, client, sample_user
):
    user = sample_user
    today = await today_helper(db, user.id)
    goal = await _goal(db, user.id)
    start = today - timedelta(days=6)
    daily = await _habit(db, user.id, goal, title="Stretch", start=start)
    # Done on its planned day, plus a skipped day and a late tick: planned two
    # days ago, ticked today (inside the grace) — it belongs to the planned day.
    await _habit_row(db, user.id, daily, today - timedelta(days=3))
    await _habit_row(db, user.id, daily, today - timedelta(days=4), status="skipped")
    await _habit_row(
        db,
        user.id,
        daily,
        today - timedelta(days=2),
        completed_at=datetime.combine(today, time(8, 0)),
    )
    quota = await _habit(
        db,
        user.id,
        goal,
        title="Lift",
        start=start,
        cadence="quota",
        period="week",
        target_count=3,
        freq="weekly",
        dow_mask=None,
    )
    await _habit_row(db, user.id, quota, today - timedelta(days=1), quota_target=3)

    response = await _history(client, user, goal, start, today)

    assert response.status_code == 200, response.text
    days = _by_date(response.json())
    titles = {d: sorted(i["title"] for i in items) for d, items in days.items() if items}
    assert titles == {
        (today - timedelta(days=3)).isoformat(): ["Stretch"],
        (today - timedelta(days=2)).isoformat(): ["Stretch"],  # late tick, planned day
        (today - timedelta(days=1)).isoformat(): ["Lift"],
    }
    assert all(i["kind"] == "habit" and i["series_id"] for v in days.values() for i in v)
    assert all(i["task_id"] is None for v in days.values() for i in v)
    # A habit's done occurrence is never also listed as a one-off task.
    assert sum(len(v) for v in days.values()) == 3


async def test_one_off_task_buckets_on_the_local_date_of_completed_at(db, client):
    user = User(email="kolkata@e.com", password_hash="x", name="K", timezone="Asia/Kolkata")
    db.add(user)
    await db.flush()
    today = await today_helper(db, user.id)
    goal = await _goal(db, user.id)
    # 20:00 UTC the day before is 01:30 on the local today in Kolkata.
    await _one_off(
        db,
        user.id,
        goal,
        title="Morning run",
        completed_at=datetime.combine(today - timedelta(days=1), time(20, 0)),
    )
    # An open task and a deleted-from-the-plan status are not "done".
    await _one_off(db, user.id, goal, title="Not yet", completed_at=None, status="confirmed")

    response = await _history(client, user, goal, today - timedelta(days=2), today)

    days = _by_date(response.json())
    assert [i["title"] for i in days[today.isoformat()]] == ["Morning run"]
    assert days[(today - timedelta(days=1)).isoformat()] == []


async def test_no_future_day_has_done_items(db, client, sample_user):
    user = sample_user
    today = await today_helper(db, user.id)
    goal = await _goal(db, user.id)
    tomorrow = today + timedelta(days=1)
    await _one_off(
        db,
        user.id,
        goal,
        title="Pre-ticked",
        completed_at=datetime.combine(tomorrow, time(12, 0)),
    )
    series = await _habit(db, user.id, goal, start=today)
    await _habit_row(db, user.id, series, tomorrow)

    response = await _history(client, user, goal, today, today + timedelta(days=3))

    body = response.json()
    assert [d["date"] for d in body["days"]] == [
        (today + timedelta(days=i)).isoformat() for i in range(4)
    ]
    assert all(d["done"] == [] for d in body["days"][1:])


async def test_window_defaults_to_the_current_local_month(db, client, sample_user):
    user = sample_user
    today = await today_helper(db, user.id)
    goal = await _goal(db, user.id)

    response = await _history(client, user, goal)

    body = response.json()
    first = date(today.year, today.month, 1)
    nxt = date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
    assert body["start"] == first.isoformat()
    assert body["end"] == (nxt - timedelta(days=1)).isoformat()
    assert len(body["days"]) == (nxt - first).days


async def test_notes_cover_all_dates_newest_first_regardless_of_the_window(db, client, sample_user):
    user = sample_user
    today = await today_helper(db, user.id)
    goal = await _goal(db, user.id)
    child = await _goal(db, user.id, "Long runs", parent_id=goal.id)
    await _note(db, user.id, goal, today - timedelta(days=400), "A year ago", 2)
    await _note(db, user.id, child, today - timedelta(days=3), "Last week", 5)
    await _note(db, user.id, goal, today, "Today", 3)

    response = await _history(client, user, goal, today, today)

    notes = response.json()["notes"]
    assert [n["note"] for n in notes] == ["Today", "Last week", "A year ago"]
    assert notes[1]["goal_id"] == child.id and notes[1]["goal_name"] == "Long runs"
    assert notes[1]["sentiment"] == 5 and notes[0]["id"]


async def test_history_works_for_an_inactive_goal_and_is_owner_scoped(db, client, sample_user):
    user = sample_user
    other = User(email="other@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    today = await today_helper(db, user.id)
    archived = await _goal(db, user.id, status="completed")
    foreign = await _goal(db, other.id, "Theirs")
    await _one_off(
        db, other.id, foreign, title="Secret", completed_at=datetime.combine(today, time(9))
    )

    assert (await _history(client, user, archived, today, today)).status_code == 200
    assert (await _history(client, user, foreign, today, today)).status_code == 404
    missing = await client.get(
        "/api/progress/goal-history", params={"goal_id": "nope"}, headers=_headers(user)
    )
    assert missing.status_code == 404
    no_id = await client.get("/api/progress/goal-history", headers=_headers(user))
    assert no_id.status_code == 422


async def test_old_transformation_calendar_route_is_gone(client, sample_user):
    response = await client.get(
        "/api/progress/transformation-calendar", headers=_headers(sample_user)
    )
    assert response.status_code == 404


async def test_a_reversed_or_overlong_window_is_refused(db, client, sample_user):
    goal = await _goal(db, sample_user.id)
    reversed_window = await _history(
        client, sample_user, goal, date(2026, 11, 30), date(2026, 11, 1)
    )
    overlong = await _history(client, sample_user, goal, date(2026, 1, 1), date(2026, 12, 31))

    assert reversed_window.status_code == 422
    assert overlong.status_code == 422


async def test_a_single_bound_takes_the_other_from_its_own_month(db, client, sample_user):
    goal = await _goal(db, sample_user.id)

    only_start = await _history(client, sample_user, goal, start=date(2027, 3, 10))
    only_end = await _history(client, sample_user, goal, end=date(2026, 2, 14))

    assert (only_start.json()["start"], only_start.json()["end"]) == ("2027-03-10", "2027-03-31")
    assert (only_end.json()["start"], only_end.json()["end"]) == ("2026-02-01", "2026-02-14")
    assert len(only_end.json()["days"]) == 14
