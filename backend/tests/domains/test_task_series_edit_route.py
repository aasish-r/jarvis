"""T10 (#310): editing and stopping a habit through the series route.

The shipped repeat edit addresses an occurrence row, which a date-set habit does
not have on a non-habit day and a fresh quota never has. ``PATCH
/api/tasks/series/{id}`` is the series-addressed write for both cadences; these
tests pin that it edits and stops a date-set habit on any day, that the Goals
payload carries the rule the row's editor opens, and that history is untouched.
"""

from datetime import date

from app.core.auth.service import create_token
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.recurrence import repeat_payload

MONTHLY_RULE = {"freq": "monthly", "month_day": 1}
# A month day about ten days from today, so no occurrence falls on today (or
# on the day either side, whatever the user's timezone) when the test runs.
OFF_TODAY_RULE = {"freq": "monthly", "month_day": (date.today().day + 9) % 28 + 1}


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _goal(client, user, name: str = "Health") -> dict:
    res = await client.post(
        "/api/goals", headers=_headers(user.id), json={"name": name, "why": "Because"}
    )
    assert res.status_code == 200, res.text
    return res.json()


async def _series(client, user, *, title="Pay rent", goal_id=None, repeat=None) -> dict:
    payload = {"title": title, "repeat": repeat or MONTHLY_RULE, "goal_id": goal_id}
    res = await client.post("/api/tasks", headers=_headers(user.id), json=payload)
    assert res.status_code == 200, res.text
    return res.json()


async def _rows(db, series_id) -> list[Task]:
    from sqlalchemy import select

    return list((await db.execute(select(Task).where(Task.series_id == series_id))).scalars().all())


async def test_a_date_set_series_is_edited_through_the_series_route(client, db, sample_user):
    """No occurrence row is needed: the series anchor itself is addressable."""
    created = await _series(client, sample_user)
    series_id = created["series_id"]

    res = await client.patch(
        f"/api/tasks/series/{series_id}",
        headers=_headers(sample_user.id),
        json={"repeat": {"freq": "weekly", "weekdays": [0, 2]}},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["repeat_label"] == "Mon, Wed"
    assert body["repeat"]["cadence"] == "date_set"
    assert body["repeat"]["weekdays"] == [0, 2]

    stored = await db.get(TaskSeries, series_id)
    assert (stored.freq, stored.dow_mask) == ("weekly", "M-W----")
    # The first rule date is re-anchored from today; history rows keep their days.
    assert stored.start_date is not None


async def test_a_date_set_habit_is_stopped_from_a_non_habit_day(client, db, sample_user):
    """A monthly rule created mid-month has no row today, yet the stop is reachable."""
    goal = await _goal(client, sample_user)
    created = await _series(client, sample_user, goal_id=goal["id"], repeat=OFF_TODAY_RULE)
    series_id = created["series_id"]
    assert await _rows(db, series_id) == []

    stopped = await client.patch(
        f"/api/tasks/series/{series_id}",
        headers=_headers(sample_user.id),
        json={"repeat": None},
    )

    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["repeat"] is None
    # The Goals habit row reads the stop as history, not as a running expectation.
    goals = (await client.get("/api/goals", headers=_headers(sample_user.id))).json()
    [habit] = goals[0]["commitments"]
    assert habit["stopped_at"] is not None
    assert habit["repeat"] is None


async def test_editing_a_series_does_not_rewrite_materialized_rows(client, db, sample_user):
    user = sample_user
    created = await _series(
        client,
        user,
        repeat={"freq": "daily"},
    )
    series_id = created["series_id"]
    # Today's occurrence materialized by the create (a daily rule matches today).
    rows_before = await _rows(db, series_id)

    await client.patch(
        f"/api/tasks/series/{series_id}",
        headers=_headers(user.id),
        json={"repeat": {"freq": "weekly", "weekdays": [0]}},
    )

    rows_after = await _rows(db, series_id)
    assert [(row.id, row.scheduled_date) for row in rows_after] == [
        (row.id, row.scheduled_date) for row in rows_before
    ]
    # The anchor is the only thing that changed.
    stored = await db.get(TaskSeries, series_id)
    assert stored.freq == "weekly"
    assert stored.materialized_through is not None


async def test_the_goals_payload_carries_the_rule_their_editor_opens(client, db, sample_user):
    """The habit row can open the one repeat editor with the current rule."""
    goal = await _goal(client, sample_user)
    quota = await _series(
        client,
        sample_user,
        title="Work out",
        goal_id=goal["id"],
        repeat={"cadence": "quota", "period": "month", "target_count": 3},
    )
    await _series(
        client, sample_user, title="Meditate", goal_id=goal["id"], repeat={"freq": "daily"}
    )

    goals = (await client.get("/api/goals", headers=_headers(sample_user.id))).json()
    by_title = {habit["title"]: habit for habit in goals[0]["commitments"]}

    monthly = by_title["Work out"]
    assert monthly["repeat"]["cadence"] == "quota"
    assert monthly["repeat"]["period"] == "month"
    assert monthly["repeat"]["target_count"] == 3
    assert monthly["period"] == "month"
    assert monthly["series_id"] == quota["series_id"]

    daily = by_title["Meditate"]
    assert daily["repeat"]["cadence"] == "date_set"
    assert daily["repeat"]["freq"] == "daily"
    series_row = await db.get(TaskSeries, daily["series_id"])
    expected = repeat_payload(series_row)
    assert expected is not None
    assert daily["repeat"]["start_date"] == series_row.start_date.isoformat()
    assert {key: value for key, value in daily["repeat"].items() if key != "start_date"} == {
        key: value for key, value in expected.items() if key != "start_date"
    }


async def test_a_monthly_quota_target_is_edited_through_the_series_route(client, sample_user):
    created = await _series(
        client,
        sample_user,
        title="Deep clean",
        repeat={"cadence": "quota", "period": "month", "target_count": 3},
    )

    res = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(sample_user.id),
        json={"repeat": {"cadence": "quota", "period": "month", "target_count": 5}},
    )

    assert res.status_code == 200, res.text
    assert res.json()["repeat_label"] == "5 times a month"
    assert res.json()["target_count"] == 5


async def test_an_invalid_series_edit_is_a_clear_400(client, sample_user):
    created = await _series(client, sample_user)

    res = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(sample_user.id),
        json={"repeat": {"cadence": "quota", "period": "week", "target_count": 99}},
    )

    assert res.status_code == 400
    assert "target_count" in res.json()["detail"]
