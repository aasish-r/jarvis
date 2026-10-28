"""T2 (#274): the quota wire — create payload, logging, series-addressed edit/stop.

A quota is created through the existing ``POST /api/tasks`` with a ``repeat`` of
``cadence="quota"``; it returns the documented quota union member and writes no
task row. Logging is its own series-addressed route (one ordinary done row per
local day), and changing the target / flipping to fixed days / stopping goes
through the first user-reachable series-addressed write, because a fresh quota
has no occurrence row to address.
"""

from datetime import date, timedelta

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput
from app.core.auth.service import create_token
from app.core.time import today as today_helper
from app.domains.tasks.models import Task, TaskSeries

QUOTA_REPEAT = {"cadence": "quota", "period": "week", "target_count": 3}


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _create_quota(client, user, **repeat) -> dict:
    payload = {"title": "Work out", "repeat": {**QUOTA_REPEAT, **repeat}}
    res = await client.post("/api/tasks", headers=_headers(user.id), json=payload)
    assert res.status_code == 200, res.text
    return res.json()


async def _series(db, user, series_id) -> TaskSeries:
    result = await db.execute(TaskSeries.__table__.select().where(TaskSeries.id == series_id))
    return result.one()


async def _rows(db, series_id) -> list[Task]:
    from sqlalchemy import select

    return list((await db.execute(select(Task).where(Task.series_id == series_id))).scalars().all())


async def test_a_quota_create_returns_the_quota_union_and_writes_no_row(client, db, sample_user):
    user = sample_user
    body = await _create_quota(client, user)

    assert body["series_id"]
    assert body["target_count"] == 3
    assert body["repeat"]["cadence"] == "quota"
    assert body["repeat"]["target_count"] == 3
    assert body["repeat_label"] == "3 times a week"
    assert "first_occurrence_date" not in body
    assert "task_id" not in body
    assert body["period_start"] <= body["period_end"]

    assert await _rows(db, body["series_id"]) == []
    series = await _series(db, user, body["series_id"])
    assert (series.cadence, series.period, series.target_count) == ("quota", "week", 3)


async def test_a_quota_create_rejects_a_weekday_mask(client, sample_user):
    res = await client.post(
        "/api/tasks",
        headers=_headers(sample_user.id),
        json={
            "title": "Work out",
            "repeat": {**QUOTA_REPEAT, "weekdays": [0, 2, 4]},
        },
    )
    assert res.status_code == 400
    assert "weekdays" in res.json()["detail"]


async def test_a_quota_create_requires_a_target(client, sample_user):
    res = await client.post(
        "/api/tasks",
        headers=_headers(sample_user.id),
        json={"title": "Work out", "repeat": {"cadence": "quota", "period": "week"}},
    )
    assert res.status_code == 400
    assert "target_count" in res.json()["detail"]


async def test_logging_writes_one_ordinary_done_row_on_the_local_day(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    today_d = await today_helper(db, user.id)

    res = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )

    assert res.status_code == 200, res.text
    logged = res.json()
    assert logged["status"] == "done"
    assert logged["scheduled_date"] == today_d.isoformat()
    assert logged["series_id"] == created["series_id"]
    assert logged["repeat_label"] == "3 times a week"
    rows = await _rows(db, created["series_id"])
    assert len(rows) == 1
    assert rows[0].quota_target == 3


async def test_logging_is_bounded_to_the_series_lifetime(client, db, sample_user):
    """A quota created today cannot be backdated before it existed, nor logged ahead."""
    user = sample_user
    created = await _create_quota(client, user)
    today_d = await today_helper(db, user.id)

    before_start = await client.post(
        f"/api/tasks/series/{created['series_id']}/log",
        headers=_headers(user.id),
        json={"date": (today_d - timedelta(days=1)).isoformat()},
    )
    future = await client.post(
        f"/api/tasks/series/{created['series_id']}/log",
        headers=_headers(user.id),
        json={"date": (today_d + timedelta(days=1)).isoformat()},
    )

    assert before_start.status_code == 400
    assert "before this quota started" in before_start.json()["detail"]
    assert future.status_code == 400


async def test_undoing_a_log_lets_the_same_day_be_logged_again(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    logged = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )
    task_id = logged.json()["id"]
    await client.delete(f"/api/tasks/{task_id}", headers=_headers(user.id))

    again = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )

    assert again.status_code == 200, again.text
    assert again.json()["id"] == task_id  # the soft-deleted row's slot is restored
    rows = await _rows(db, created["series_id"])
    assert [row.deleted_at for row in rows] == [None]


async def test_a_second_log_on_the_same_day_counts_the_same_row(client, db, sample_user):
    """Two sessions in one day are one per-day row whose count is 2 (T10 #310)."""
    user = sample_user
    created = await _create_quota(client, user)
    first = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )
    second = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )

    assert first.status_code == 200
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["count"] == 2
    rows = await _rows(db, created["series_id"])
    assert len(rows) == 1
    assert rows[0].quota_count == 2


async def test_the_log_route_accepts_an_explicit_count(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    res = await client.post(
        f"/api/tasks/series/{created['series_id']}/log",
        headers=_headers(user.id),
        json={"count": 2},
    )

    assert res.status_code == 200, res.text
    assert res.json()["count"] == 2
    rows = await _rows(db, created["series_id"])
    assert (len(rows), rows[0].quota_count) == (1, 2)


async def test_a_counted_log_reports_the_sum_in_the_quota_read(client, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    await client.post(
        f"/api/tasks/series/{created['series_id']}/log",
        headers=_headers(user.id),
        json={"count": 2},
    )

    quotas = (await client.get("/api/tasks/quotas", headers=_headers(user.id))).json()
    [card] = quotas
    assert card["done_count"] == 2
    assert card["progress_label"] == "2 of 3 this week · 1 left"


async def test_logging_is_rejected_for_a_fixed_day_series(client, sample_user):
    res = await client.post(
        "/api/tasks",
        headers=_headers(sample_user.id),
        json={
            "title": "Study",
            "repeat": {"freq": "weekly", "weekdays": [0, 2, 4]},
        },
    )
    series_id = res.json()["series_id"]

    log = await client.post(
        f"/api/tasks/series/{series_id}/log", headers=_headers(sample_user.id), json={}
    )

    assert log.status_code == 400
    assert "not a quota" in log.json()["detail"]


async def test_changing_the_target_keeps_completions_historical(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )

    res = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": {**QUOTA_REPEAT, "target_count": 5}},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["repeat"]["target_count"] == 5
    assert body["repeat_label"] == "5 times a week"
    assert body["target_count"] == 5
    series = await _series(db, user, created["series_id"])
    assert series.target_count == 5
    rows = await _rows(db, created["series_id"])
    assert [row.quota_target for row in rows] == [3]  # the past keeps its denominator


async def test_flipping_between_quota_and_fixed_days(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)

    flipped = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": {"freq": "weekly", "weekdays": [0, 2, 4]}},
    )
    assert flipped.status_code == 200, flipped.text
    assert flipped.json()["repeat"]["cadence"] == "date_set"
    assert flipped.json()["repeat"]["weekdays"] == [0, 2, 4]
    series = await _series(db, user, created["series_id"])
    assert (series.cadence, series.target_count, series.dow_mask) == ("date_set", None, "M-W-F--")

    back = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": QUOTA_REPEAT},
    )
    assert back.status_code == 200, back.text
    assert back.json()["repeat"]["cadence"] == "quota"
    series = await _series(db, user, created["series_id"])
    assert (series.cadence, series.target_count) == ("quota", 3)


async def test_stopping_a_quota_and_the_stop_is_final(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)

    stopped = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": None},
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["repeat"] is None
    assert stopped.json()["repeat_label"] is None
    series = await _series(db, user, created["series_id"])
    assert series.ended_at is not None

    log = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )
    assert log.status_code == 400
    assert "stopped" in log.json()["detail"]


async def test_a_series_edit_requires_the_repeat_field(client, sample_user):
    created = await _create_quota(client, sample_user)
    res = await client.patch(
        f"/api/tasks/series/{created['series_id']}", headers=_headers(sample_user.id), json={}
    )
    assert res.status_code == 400


async def test_unknown_and_foreign_series_are_404(client, sample_user):
    res = await client.patch(
        "/api/tasks/series/nope",
        headers=_headers(sample_user.id),
        json={"repeat": QUOTA_REPEAT},
    )
    assert res.status_code == 404
    log = await client.post("/api/tasks/series/nope/log", headers=_headers(sample_user.id), json={})
    assert log.status_code == 404


async def test_a_date_set_read_still_echoes_its_cadence(client, db, sample_user):
    user = sample_user
    today_d = await today_helper(db, user.id)
    created = await client.post(
        "/api/tasks",
        headers=_headers(user.id),
        json={"title": "Study", "repeat": {"freq": "weekly", "weekdays": [today_d.weekday()]}},
    )
    task = created.json()

    assert task["repeat"]["cadence"] == "date_set"
    assert task["repeat"]["target_count"] is None


async def test_the_capability_create_quota_output_and_undo(db, sample_user):
    user = sample_user
    registry = build_default_registry()
    context = CapabilityContext(db=db, user_id=user.id, today=await today_helper(db, user.id))

    result = await registry.get("tasks.create").run(
        context,
        CreateTaskInput(
            title="Work out",
            repeat={
                "cadence": "quota",
                "period": "week",
                "target_count": 2,
            },
        ),
    )

    assert result.output["task_id"] is None
    assert result.output["target_count"] == 2
    assert result.output["period_start"]
    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_series"
    series = await db.execute(
        TaskSeries.__table__.select().where(TaskSeries.id == result.output["series_id"])
    )
    assert series.one().cadence == "quota"


async def test_a_quota_log_undo_is_the_ordinary_task_delete(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    logged = await client.post(
        f"/api/tasks/series/{created['series_id']}/log", headers=_headers(user.id), json={}
    )
    task_id = logged.json()["id"]

    deleted = await client.delete(f"/api/tasks/{task_id}", headers=_headers(user.id))

    assert deleted.status_code in (200, 204)
    rows = await _rows(db, created["series_id"])
    assert [row.deleted_at is not None for row in rows] == [True]


@pytest.mark.parametrize("count", [0, 8])
async def test_a_target_outside_the_week_bounds_is_rejected(client, sample_user, count):
    res = await client.post(
        "/api/tasks",
        headers=_headers(sample_user.id),
        json={"title": "Work out", "repeat": {**QUOTA_REPEAT, "target_count": count}},
    )
    # The schema stays permissive (the dispatcher owns consistency), so the
    # domain answers with a clear 400 rather than a wire-shape 422.
    assert res.status_code == 400


async def test_a_monthly_quota_is_created_logged_edited_and_stopped(client, db, sample_user):
    """The whole accepted path for "3 times a month" (T10 #310)."""
    user = sample_user
    created = await _create_quota(client, user, cadence="quota", period="month", target_count=3)
    assert created["repeat_label"] == "3 times a month"
    assert created["repeat"]["period"] == "month"

    logged = await client.post(
        f"/api/tasks/series/{created['series_id']}/log",
        headers=_headers(user.id),
        json={"count": 2},
    )
    assert logged.status_code == 200, logged.text

    quotas = (await client.get("/api/tasks/quotas", headers=_headers(user.id))).json()
    [card] = quotas
    assert (card["period"], card["done_count"], card["target_count"]) == ("month", 2, 3)
    assert card["progress_label"] == "2 of 3 this month · 1 left"

    # Editing the target goes through the series route even though there is a row.
    edited = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": {**QUOTA_REPEAT, "period": "month", "target_count": 4}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["repeat_label"] == "4 times a month"

    stopped = await client.patch(
        f"/api/tasks/series/{created['series_id']}",
        headers=_headers(user.id),
        json={"repeat": None},
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["repeat"] is None


@pytest.mark.parametrize("count", [0, 32])
async def test_a_target_outside_the_month_bounds_is_rejected(client, sample_user, count):
    res = await client.post(
        "/api/tasks",
        headers=_headers(sample_user.id),
        json={
            "title": "Work out",
            "repeat": {**QUOTA_REPEAT, "period": "month", "target_count": count},
        },
    )
    assert res.status_code == 400


async def test_the_week_span_anchor_matches_the_commitment_read(client, db, sample_user):
    """A quota's period is the same Monday-anchored local week the goals read uses."""
    user = sample_user
    created = await _create_quota(client, user)
    start = date.fromisoformat(created["period_start"])
    end = date.fromisoformat(created["period_end"])
    assert start.weekday() == 0
    assert (end - start) == timedelta(days=7)
    today_d = await today_helper(db, user.id)
    assert start <= today_d < end
