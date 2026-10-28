from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.models import User
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.tasks.models import Task, TaskSeries


@pytest.fixture
async def auth_headers(client):
    # pragma: allowlist secret
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "alpha@example.com",
            "password": "pass1234",  # pragma: allowlist secret
            "name": "Alpha",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture
async def auth_and_calendar_seed(client):
    # pragma: allowlist secret
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "nova@example.com",
            "password": "pass1234",  # pragma: allowlist secret
            "name": "Nova",
        },
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    parent = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Become unrecognisable in 6 months", "category": "transformation"},
    )
    child = await client.post(
        "/api/goals",
        headers=headers,
        json={
            "name": "Weight reduction",
            "category": "body",
            "parent_goal_id": parent.json()["id"],
        },
    )
    await client.post(
        f"/api/goals/{child.json()['id']}/progress",
        headers=headers,
        json={"note": "Scale moved and the run felt clean", "sentiment": 5, "date": "2026-07-02"},
    )
    return headers, parent.json()["id"]


async def test_transformation_calendar_empty_state(client, auth_headers):
    res = await client.get("/api/progress/transformation-calendar", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["goal"] is None
    assert body["fronts"] == []
    assert body["days"] == []
    assert body["weekly_wins"] == []
    assert body["commitments"] == []


async def test_transformation_calendar_blanks_future_days(client, auth_headers):
    body = (
        await client.get(
            "/api/progress/transformation-calendar?start=2099-07-01&end=2099-07-31",
            headers=auth_headers,
        )
    ).json()
    assert body["days"]
    assert all(day["front_ids"] == [] for day in body["days"])


async def test_transformation_calendar_uses_parent_goal_and_evidence(
    client, auth_and_calendar_seed
):
    headers, goal_id = auth_and_calendar_seed
    body = (
        await client.get(
            f"/api/progress/transformation-calendar?goal_id={goal_id}&start=2026-07-01&end=2026-07-31",
            headers=headers,
        )
    ).json()
    assert body["goal"]["name"] == "Become unrecognisable in 6 months"
    assert body["fronts"][0]["icon"] in {
        "dumbbell",
        "briefcase",
        "target",
        "book",
        "wallet",
        "flag",
    }
    assert any(day["quality"]["goal_evidence"] for day in body["days"])
    assert body["commitments"] == []


async def test_transformation_calendar_carries_window_commitments(
    client, db, auth_and_calendar_seed
):
    headers, parent_id = auth_and_calendar_seed
    goals = (await client.get("/api/goals", headers=headers)).json()
    child = next(goal for goal in goals if goal["parent_goal_id"] == parent_id)
    user = (await db.execute(select(User).where(User.email == "nova@example.com"))).scalar_one()

    series = TaskSeries(
        user_id=user.id,
        title="Study 1 lecture",
        freq="daily",
        interval=1,
        start_date=date(2026, 7, 1),
        goal_id=child["id"],
    )
    db.add(series)
    await db.flush()
    db.add(
        Task(
            user_id=user.id,
            title="Study 1 lecture",
            status="done",
            scheduled_date=date(2026, 7, 1),
            series_id=series.id,
            goal_id=child["id"],
            completed_at=datetime(2026, 7, 1, 8, tzinfo=UTC),
        )
    )
    await db.flush()

    body = (
        await client.get(
            f"/api/progress/transformation-calendar?goal_id={parent_id}&start=2026-07-01&end=2026-07-07",
            headers=headers,
        )
    ).json()

    [commitment] = body["commitments"]
    assert commitment["series_id"] == series.id
    # The selected parent plus its fronts are read; this one belongs to the child.
    assert commitment["goal_id"] == child["id"]
    assert commitment["title"] == "Study 1 lecture"
    assert commitment["cadence"] == "Daily"
    assert commitment["cadence_kind"] == "date_set"
    # Date-set keeps its window-based counts unchanged: the one logged day.
    assert commitment["planned_this_week"] == 1
    assert commitment["done_this_week"] == 1
    assert commitment["stopped_at"] is None
    # One state per day of the requested window, so a day click needs no request.
    assert [state["date"] for state in commitment["states"]] == [
        f"2026-07-{day:02d}" for day in range(1, 8)
    ]
    assert commitment["states"][0]["state"] == "done"
    assert commitment["states"][1]["state"] == "not_planned"


async def test_transformation_calendar_carries_a_quota_commitment(
    client, db, auth_and_calendar_seed
):
    """The calendar passes a quota's week counts through untouched (#277).

    The day detail needs the target/done without parsing the label, and the
    block must say it is a quota so the copy never falls back to repeat days.
    """
    headers, parent_id = auth_and_calendar_seed
    goals = (await client.get("/api/goals", headers=headers)).json()
    child = next(goal for goal in goals if goal["parent_goal_id"] == parent_id)
    user = (await db.execute(select(User).where(User.email == "nova@example.com"))).scalar_one()

    today_d = await today_helper(db, user.id)
    week_start, week_end = week_span(today_d)
    series = TaskSeries(
        user_id=user.id,
        title="Workout",
        freq="weekly",
        interval=1,
        start_date=week_start,
        goal_id=child["id"],
        cadence="quota",
        period="week",
        target_count=3,
    )
    db.add(series)
    await db.flush()
    db.add(
        Task(
            user_id=user.id,
            title="Workout",
            status="done",
            scheduled_date=today_d,
            series_id=series.id,
            goal_id=child["id"],
            quota_target=3,
            completed_at=datetime.now(UTC),
        )
    )
    await db.flush()

    body = (
        await client.get(
            "/api/progress/transformation-calendar"
            f"?goal_id={parent_id}&start={week_start.isoformat()}"
            f"&end={(week_end - timedelta(days=1)).isoformat()}",
            headers=headers,
        )
    ).json()

    [commitment] = body["commitments"]
    assert commitment["cadence_kind"] == "quota"
    assert commitment["cadence"] == "3 times a week"
    assert commitment["planned_this_week"] == 3
    assert commitment["done_this_week"] == 1
    assert len(commitment["states"]) == 7
    states = {state["date"]: state["state"] for state in commitment["states"]}
    assert states[today_d.isoformat()] == "done"
    assert states[week_start.isoformat()] in {"done", "not_planned"}


async def test_transformation_calendar_carries_a_missed_day_state(
    client, db, auth_and_calendar_seed
):
    """The day detail keeps the Missed evidence an auto-close left behind (#310)."""
    headers, parent_id = auth_and_calendar_seed
    goals = (await client.get("/api/goals", headers=headers)).json()
    child = next(goal for goal in goals if goal["parent_goal_id"] == parent_id)
    user = (await db.execute(select(User).where(User.email == "nova@example.com"))).scalar_one()

    series = TaskSeries(
        user_id=user.id,
        title="Meditate",
        freq="daily",
        interval=1,
        start_date=date(2026, 7, 1),
        goal_id=child["id"],
    )
    db.add(series)
    await db.flush()
    db.add(
        Task(
            user_id=user.id,
            title="Meditate",
            status="skipped",
            scheduled_date=date(2026, 7, 2),
            series_id=series.id,
            goal_id=child["id"],
            auto_skipped_at=datetime(2026, 7, 4, 8, tzinfo=UTC),
        )
    )
    await db.flush()

    body = (
        await client.get(
            f"/api/progress/transformation-calendar?goal_id={parent_id}"
            "&start=2026-07-01&end=2026-07-07",
            headers=headers,
        )
    ).json()

    [commitment] = body["commitments"]
    assert commitment["period"] == "week"
    states = {state["date"]: state["state"] for state in commitment["states"]}
    # The system close stays distinguishable from a user skip and from an
    # open/planned day, exactly as the Goals card reads it (ADR-0038).
    assert states["2026-07-02"] == "missed"


async def test_transformation_calendar_carries_a_monthly_quota_commitment(
    client, db, auth_and_calendar_seed
):
    """A monthly quota reads its month's numbers and its own period word (#310)."""
    headers, parent_id = auth_and_calendar_seed
    goals = (await client.get("/api/goals", headers=headers)).json()
    child = next(goal for goal in goals if goal["parent_goal_id"] == parent_id)
    user = (await db.execute(select(User).where(User.email == "nova@example.com"))).scalar_one()

    today_d = await today_helper(db, user.id)
    month_start = date(today_d.year, today_d.month, 1)
    series = TaskSeries(
        user_id=user.id,
        title="Deep clean",
        freq="monthly",
        interval=1,
        start_date=month_start,
        goal_id=child["id"],
        cadence="quota",
        period="month",
        target_count=3,
    )
    db.add(series)
    await db.flush()
    db.add(
        Task(
            user_id=user.id,
            title="Deep clean",
            status="done",
            scheduled_date=month_start,
            series_id=series.id,
            goal_id=child["id"],
            quota_target=3,
            quota_count=2,
            completed_at=datetime.now(UTC),
        )
    )
    await db.flush()

    body = (
        await client.get(
            "/api/progress/transformation-calendar"
            f"?goal_id={parent_id}&start={month_start.isoformat()}"
            f"&end={(month_start + timedelta(days=6)).isoformat()}",
            headers=headers,
        )
    ).json()

    [commitment] = body["commitments"]
    assert commitment["cadence_kind"] == "quota"
    assert commitment["cadence"] == "3 times a month"
    assert commitment["period"] == "month"
    assert (commitment["planned_this_week"], commitment["done_this_week"]) == (3, 2)
