"""T5 (#248): lifecycle gestures over a repeating task.

Everything here rides an ordinary task action: the internal series anchor is
never a noun the user edits. The gestures are "edit the rule from now", "edit
other fields from now", "stop repeating" (undoable through a hidden series
restore), defer (with a collision guard) and delete-one-day (never re-created,
restorable from Trash). Resolved rows are evidence: an edit to one changes that
day only and never the rule.

Undo assertions run the hidden restore Capability a write's ``UndoSpec`` names,
exactly as the conversation undo route does.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput, UpdateTaskInput
from app.core.time import today as today_helper
from app.core.time import user_tz
from app.domains.notifications.models import Notification
from app.domains.tasks.materialization import materialize_occurrences
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.recurrence import RepeatRuleInput
from app.domains.tasks.service import restore_deleted_tasks


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "lifecycle-series@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


def _context(db, user_id: str) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user_id, today=date.today())


async def _apply_undo(db, user_id: str, result):
    """Run the hidden undo Capability a write returned, as the undo route does."""
    undo = build_default_registry().get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, user_id), params)


async def _series_row(db, user_id: str) -> TaskSeries:
    result = await db.execute(select(TaskSeries).where(TaskSeries.user_id == user_id))
    return result.scalars().one()


async def _tasks(db, user_id: str, *, include_deleted: bool = False) -> list[Task]:
    query = select(Task).where(Task.user_id == user_id)
    if not include_deleted:
        query = query.where(Task.deleted_at.is_(None))
    return list((await db.execute(query.order_by(Task.scheduled_date))).scalars().all())


async def _make_anchor(
    db,
    user_id: str,
    *,
    start_date: date,
    watermark: date | None,
    title: str = "Work out",
    freq: str = "daily",
    interval: int = 1,
    dow_mask: str | None = None,
    until: date | None = None,
    count: int | None = None,
    scheduled_time: time | None = None,
) -> TaskSeries:
    """Seed an internal anchor directly (the user never sees or edits it)."""
    series = TaskSeries(
        user_id=user_id,
        title=title,
        description="Daily habit",
        priority=2,
        life_area="personal",
        estimated_minutes=30,
        effort_level="medium",
        effort_category="fitness",
        scheduled_time=scheduled_time,
        source="manual",
        freq=freq,
        interval=interval,
        dow_mask=dow_mask,
        month_day=None,
        until=until,
        count=count,
        start_date=start_date,
        materialized_through=watermark,
    )
    db.add(series)
    await db.flush()
    return series


async def _make_occurrence(db, user_id: str, series: TaskSeries, on: date, **fields) -> Task:
    task = Task(
        user_id=user_id,
        title=fields.pop("title", series.title),
        priority=fields.pop("priority", series.priority),
        life_area=fields.pop("life_area", series.life_area),
        status=fields.pop("status", "scheduled"),
        scheduled_date=on,
        scheduled_time=fields.pop("scheduled_time", series.scheduled_time),
        series_id=series.id,
        **fields,
    )
    db.add(task)
    await db.flush()
    return task


# --- Rule edit from now ------------------------------------------------------


async def test_rule_edit_from_now_updates_the_anchor_and_keeps_the_row(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    row = created.json()
    weekday = today_d.weekday()

    res = await client.patch(
        f"/api/tasks/{row['id']}",
        headers=headers,
        json={"repeat": {"freq": "weekly", "weekdays": [weekday]}},
    )

    assert res.status_code == 200, res.text
    assert res.json()["repeat"]["freq"] == "weekly"
    series = await _series_row(db, user_id)
    assert series.freq == "weekly"
    assert series.dow_mask is not None
    assert series.start_date == today_d
    assert len(await _tasks(db, user_id)) == 1  # materialized rows keep their dates


async def test_rule_edit_on_a_resolved_row_is_rejected(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]
    series = await _series_row(db, user_id)
    before = (series.freq, series.start_date, series.ended_at)
    await client.post(f"/api/tasks/{task_id}/complete", headers=headers)

    res = await client.patch(
        f"/api/tasks/{task_id}", headers=headers, json={"repeat": {"freq": "weekly"}}
    )

    assert res.status_code == 400, res.text
    assert "open occurrence" in res.json()["detail"]
    series = await _series_row(db, user_id)
    assert (series.freq, series.start_date, series.ended_at) == before


async def test_rule_edit_on_a_skipped_row_is_also_rejected(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]
    await client.post(f"/api/tasks/{task_id}/skip", headers=headers, json={"reason": "sick"})

    res = await client.patch(f"/api/tasks/{task_id}", headers=headers, json={"repeat": None})

    assert res.status_code == 400, res.text
    assert (await _series_row(db, user_id)).ended_at is None


async def test_rule_change_bounds_future_materialization_from_now(client, auth_and_user, db):
    """Already-materialized days stay; days the new rule allows are what gets created."""
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_anchor(
        db, user_id, start_date=today_d - timedelta(days=4), watermark=today_d - timedelta(days=3)
    )
    old_row = await _make_occurrence(db, user_id, series, today_d - timedelta(days=3))

    # "from now" changes the rule while yesterday-ish rows are left untouched.
    res = await client.patch(
        f"/api/tasks/{old_row.id}",
        headers=headers,
        json={"repeat": {"freq": "weekly", "weekdays": [today_d.weekday()]}},
    )
    assert res.status_code == 200, res.text

    await materialize_occurrences(db, user_id)
    rows = await _tasks(db, user_id)
    new_dates = {row.scheduled_date for row in rows if row.id != old_row.id}
    assert new_dates == {today_d}
    assert (await db.get(Task, old_row.id)).scheduled_date == today_d - timedelta(days=3)


# --- From-now field propagation ---------------------------------------------


async def test_open_occurrence_field_edit_propagates_the_template_to_the_anchor(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Work out", "priority": 2, "repeat": {"freq": "daily"}},
    )
    task_id = created.json()["id"]

    res = await client.patch(
        f"/api/tasks/{task_id}",
        headers=headers,
        json={
            "title": "Train",
            "description": "Gym session",
            "priority": 1,
            "estimated_minutes": 45,
            "effort_level": "high",
            "effort_category": "fitness",
            "scheduled_time": "18:00",
        },
    )

    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Train"
    series = await _series_row(db, user_id)
    assert series.title == "Train"
    assert series.description == "Gym session"
    assert series.priority == 1
    assert series.estimated_minutes == 45
    assert series.effort_level == "high"
    assert series.effort_category == "fitness"
    assert series.scheduled_time == time(18, 0)


async def test_open_occurrence_goal_edit_propagates_goal_and_life_area(client, auth_and_user, db):
    headers, user_id = auth_and_user
    goal = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Run a marathon", "category": "health", "life_area": "work"},
    )
    assert goal.status_code == 200, goal.text
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Run", "repeat": {"freq": "daily"}}
    )

    res = await client.patch(
        f"/api/tasks/{created.json()['id']}", headers=headers, json={"goal_id": goal.json()["id"]}
    )

    assert res.status_code == 200, res.text
    series = await _series_row(db, user_id)
    assert series.goal_id == goal.json()["id"]
    assert series.life_area == "work"


async def test_resolved_row_field_edit_changes_its_history_only(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Work out", "priority": 2, "repeat": {"freq": "daily"}},
    )
    task_id = created.json()["id"]
    before = await _series_row(db, user_id)
    anchor_before = (before.title, before.priority, before.estimated_minutes, before.scheduled_time)
    await client.post(f"/api/tasks/{task_id}/complete", headers=headers)

    res = await client.patch(
        f"/api/tasks/{task_id}",
        headers=headers,
        json={"title": "Old workout", "priority": 5, "estimated_minutes": 10},
    )

    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Old workout"
    row = await db.get(Task, task_id)
    assert row.status == "done"
    series = await _series_row(db, user_id)
    assert (series.title, series.priority, series.estimated_minutes, series.scheduled_time) == (
        anchor_before
    )


# --- Stop repeating + hidden series undo ------------------------------------


async def test_stop_repeat_sets_the_end_marker_and_blocks_generation(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]

    res = await client.patch(f"/api/tasks/{task_id}", headers=headers, json={"repeat": None})

    assert res.status_code == 200, res.text
    assert res.json()["repeat"] is None
    series = await _series_row(db, user_id)
    assert series.ended_at is not None
    # Already-materialized rows remain ordinary tasks.
    assert [row.id for row in await _tasks(db, user_id)] == [task_id]
    # Even with the watermark wound back, an ended series creates nothing.
    series.materialized_through = today_d - timedelta(days=1)
    await db.flush()
    assert await materialize_occurrences(db, user_id) == 0


async def test_stop_repeat_capability_offers_a_hidden_series_restore(db, sample_user):
    registry = build_default_registry()
    today_d = await today_helper(db, sample_user.id)
    series = await _make_anchor(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=1),
        watermark=today_d - timedelta(days=1),
    )
    row = await _make_occurrence(db, sample_user.id, series, today_d - timedelta(days=1))

    result = await registry.get("tasks.update").run(
        _context(db, sample_user.id), UpdateTaskInput(task_id=row.id, repeat=None)
    )

    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_series"
    assert registry.get("tasks.restore_series").hidden is True
    assert (await _series_row(db, sample_user.id)).ended_at is not None
    assert await materialize_occurrences(db, sample_user.id) == 0  # stopped

    await _apply_undo(db, sample_user.id, result)

    assert (await _series_row(db, sample_user.id)).ended_at is None
    assert await materialize_occurrences(db, sample_user.id) == 1  # resumed
    assert [row.scheduled_date for row in await _tasks(db, sample_user.id)] == [
        today_d - timedelta(days=1),
        today_d,
    ]


async def test_rule_edit_capability_undo_restores_the_prior_rule(db, sample_user):
    registry = build_default_registry()
    created = await registry.get("tasks.create").run(
        _context(db, sample_user.id),
        CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
    )
    task_id = created.output["task_id"]

    result = await registry.get("tasks.update").run(
        _context(db, sample_user.id),
        UpdateTaskInput(
            task_id=task_id,
            repeat=RepeatRuleInput(freq="weekly", weekdays=[0, 2, 4]),
        ),
    )
    assert result.undo is not None and result.undo.capability == "tasks.restore_series"
    assert (await _series_row(db, sample_user.id)).freq == "weekly"

    await _apply_undo(db, sample_user.id, result)

    series = await _series_row(db, sample_user.id)
    assert series.freq == "daily"
    assert series.dow_mask is None


# --- From-now composite undo -------------------------------------------------


async def test_from_now_field_edit_capability_returns_a_composite_undo(db, sample_user):
    registry = build_default_registry()
    today_d = await today_helper(db, sample_user.id)
    created = await registry.get("tasks.create").run(
        _context(db, sample_user.id),
        CreateTaskInput(
            title="Work out",
            priority=2,
            estimated_minutes=30,
            repeat=RepeatRuleInput(freq="daily"),
        ),
    )
    task_id = created.output["task_id"]

    result = await registry.get("tasks.update").run(
        _context(db, sample_user.id),
        UpdateTaskInput(task_id=task_id, title="Train", priority=1, estimated_minutes=45),
    )

    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_occurrence"
    assert registry.get("tasks.restore_occurrence").hidden is True
    assert "series" in result.undo.params
    assert result.undo.params["series"]["title"] == "Work out"

    await _apply_undo(db, sample_user.id, result)

    row = await db.get(Task, task_id)
    assert (row.title, row.priority, row.estimated_minutes) == ("Work out", 2, 30)
    series = await _series_row(db, sample_user.id)
    assert (series.title, series.priority, series.estimated_minutes) == ("Work out", 2, 30)
    assert series.start_date == today_d


async def test_resolved_row_field_edit_keeps_the_plain_row_undo(db, sample_user):
    registry = build_default_registry()
    created = await registry.get("tasks.create").run(
        _context(db, sample_user.id),
        CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
    )
    task_id = created.output["task_id"]
    from app.ai.capabilities.tasks import CompleteTaskInput

    await registry.get("tasks.complete").run(
        _context(db, sample_user.id), CompleteTaskInput(task_id=task_id)
    )
    anchor_before = (await _series_row(db, sample_user.id)).title

    result = await registry.get("tasks.update").run(
        _context(db, sample_user.id), UpdateTaskInput(task_id=task_id, title="Old workout")
    )

    assert result.undo is not None and result.undo.capability == "tasks.restore"
    assert (await _series_row(db, sample_user.id)).title == anchor_before


# --- Defer: one day only, collisions rejected --------------------------------


async def test_defer_collision_with_another_occurrence_is_a_clear_422(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_anchor(db, user_id, start_date=today_d, watermark=today_d)
    task = await _make_occurrence(db, user_id, series, today_d)
    await _make_occurrence(db, user_id, series, today_d - timedelta(days=1))

    res = await client.post(
        f"/api/tasks/{task.id}/defer",
        headers=headers,
        json={"new_date": (today_d - timedelta(days=1)).isoformat()},
    )

    assert res.status_code == 422, res.text
    assert "already" in res.json()["detail"]
    row = await db.get(Task, task.id)
    assert row.scheduled_date == today_d
    assert row.deferred_count == 0


async def test_defer_moves_only_that_day_without_changing_the_rule(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_anchor(db, user_id, start_date=today_d, watermark=today_d)
    task = await _make_occurrence(db, user_id, series, today_d)
    before = (series.freq, series.start_date, series.materialized_through)

    new_date = today_d + timedelta(days=3)
    res = await client.post(
        f"/api/tasks/{task.id}/defer",
        headers=headers,
        json={"new_date": new_date.isoformat()},
    )

    assert res.status_code == 200, res.text
    row = await db.get(Task, task.id)
    assert row.scheduled_date == new_date
    assert row.deferred_count == 1
    series = await _series_row(db, user_id)
    assert (series.freq, series.start_date, series.materialized_through) == before


async def test_deferred_occurrence_keeps_its_slot_against_the_materializer(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_anchor(db, user_id, start_date=today_d, watermark=today_d)
    task = await _make_occurrence(db, user_id, series, today_d)
    target = today_d - timedelta(days=1)
    res = await client.post(
        f"/api/tasks/{task.id}/defer", headers=headers, json={"new_date": target.isoformat()}
    )
    assert res.status_code == 200, res.text

    series.materialized_through = today_d - timedelta(days=2)
    await db.flush()
    await materialize_occurrences(db, user_id)

    on_target = [row for row in await _tasks(db, user_id) if row.scheduled_date == target]
    assert len(on_target) == 1


# --- Delete one day, restore from Trash --------------------------------------


async def test_delete_one_day_is_not_recreated_and_trash_restore_continues(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_anchor(
        db,
        user_id,
        start_date=today_d - timedelta(days=1),
        watermark=today_d - timedelta(days=1),
    )
    removed = await _make_occurrence(db, user_id, series, today_d - timedelta(days=1))

    delete = await client.delete(f"/api/tasks/{removed.id}", headers=headers)
    assert delete.status_code == 200, delete.text
    assert await _tasks(db, user_id) == []

    # Later materialization never resurrects the removed day (it still occupies
    # its unique slot), while the series itself keeps going.
    assert await materialize_occurrences(db, user_id) == 1
    live = await _tasks(db, user_id)
    assert [row.scheduled_date for row in live] == [today_d]
    everything = await _tasks(db, user_id, include_deleted=True)
    assert [row.scheduled_date for row in everything] == [
        today_d - timedelta(days=1),
        today_d,
    ]

    restored = await restore_deleted_tasks(db, user_id, [removed.id])
    assert [row.id for row in restored] == [removed.id]
    assert [row.scheduled_date for row in await _tasks(db, user_id)] == [
        today_d - timedelta(days=1),
        today_d,
    ]


# --- End conditions, reminders, reference numbers ---------------------------


async def test_until_bounds_generation_at_the_lifecycle_level(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    await _make_anchor(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=2),
        watermark=None,
        until=today_d - timedelta(days=1),
    )

    await materialize_occurrences(db, sample_user.id)

    dates = [row.scheduled_date for row in await _tasks(db, sample_user.id)]
    assert dates == [today_d - timedelta(days=2), today_d - timedelta(days=1)]


async def test_count_bounds_generation_at_the_lifecycle_level(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    await _make_anchor(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=3),
        watermark=None,
        count=2,
    )

    await materialize_occurrences(db, sample_user.id)

    dates = [row.scheduled_date for row in await _tasks(db, sample_user.id)]
    assert dates == [today_d - timedelta(days=3), today_d - timedelta(days=2)]


async def test_timed_series_reminds_once_per_occurrence_and_untimed_never(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    tz = await user_tz(db, sample_user.id)
    # A fixed +2h offset wraps past midnight when the suite runs late, which puts
    # the reminder in the past and flips this test red without any product bug.
    # Use the end of the same local day instead, and skip the last minute.
    now_local = datetime.now(UTC).astimezone(tz)
    end_of_day = now_local.replace(hour=23, minute=59, second=0, microsecond=0)
    if end_of_day <= now_local:
        pytest.skip("no later same-day wall clock left to schedule a reminder")
    future = end_of_day.time()

    timed = await _make_anchor(
        db, sample_user.id, start_date=today_d, watermark=None, scheduled_time=future
    )
    await _make_anchor(db, sample_user.id, start_date=today_d, watermark=None, title="Journal")
    await materialize_occurrences(db, sample_user.id)

    rows = await _tasks(db, sample_user.id)
    timed_rows = [row for row in rows if row.series_id == timed.id]
    assert len(timed_rows) == 1
    notifications = list((await db.execute(select(Notification))).scalars().all())
    refs = {notification.ref_id for notification in notifications}
    assert refs == {timed_rows[0].id}
    assert [n.kind for n in notifications] == ["task_reminder"]


async def test_occurrence_reference_numbers_stay_unique(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    await _make_anchor(db, sample_user.id, start_date=today_d - timedelta(days=2), watermark=None)
    await materialize_occurrences(db, sample_user.id)
    await materialize_occurrences(db, sample_user.id)

    rows = await _tasks(db, sample_user.id)
    references = [row.reference_number for row in rows]
    assert len(references) == len(set(references))
    assert sorted(references) == list(range(1000, 1000 + len(references)))


async def test_undo_of_a_late_completion_restores_the_missed_provenance(db, sample_user):
    from app.ai.capabilities.tasks import CompleteTaskInput

    registry = build_default_registry()
    today_d = await today_helper(db, sample_user.id)
    series = await _make_anchor(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=3),
        watermark=today_d - timedelta(days=3),
    )
    missed_at = datetime.now(UTC)
    occurrence = await _make_occurrence(
        db,
        sample_user.id,
        series,
        today_d - timedelta(days=3),
        status="skipped",
        auto_skipped_at=missed_at,
    )

    result = await registry.get("tasks.complete").run(
        _context(db, sample_user.id), CompleteTaskInput(task_id=occurrence.id)
    )

    assert result.undo is not None and result.undo.capability == "tasks.restore"
    assert result.undo.params["auto_skipped_at"] is not None
    assert (await db.get(Task, occurrence.id)).auto_skipped_at is None

    await _apply_undo(db, sample_user.id, result)

    restored = await db.get(Task, occurrence.id)
    assert restored.status == "skipped"
    assert restored.auto_skipped_at is not None
    assert restored.missed is True
    assert restored.completed_at is None


# --- Series-date collision safety (#task-21) ---------------------------------
#
# The (series_id, scheduled_date) unique index includes soft-deleted rows, so a
# second row for the same day can never be written. The routes must report that
# as a clear 4xx, not leak an unhandled IntegrityError as a 500.


async def _collision_rows(db, user_id: str) -> tuple[Task, Task]:
    today_d = await today_helper(db, user_id)
    yesterday = today_d - timedelta(days=1)
    series = await _make_anchor(db, user_id, start_date=yesterday, watermark=None)
    await _make_occurrence(db, user_id, series, yesterday)
    row = await _make_occurrence(db, user_id, series, today_d)
    return row, series


async def test_update_date_onto_an_occupied_series_day_is_a_clear_400(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    row, _ = await _collision_rows(db, user_id)

    res = await client.patch(
        f"/api/tasks/{row.id}",
        headers=headers,
        json={"scheduled_date": (today_d - timedelta(days=1)).isoformat()},
    )

    assert res.status_code == 400, res.text
    assert "already has an occurrence" in res.json()["detail"]
    assert (await db.get(Task, row.id)).scheduled_date == today_d


async def test_schedule_onto_an_occupied_series_day_is_a_clear_400(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    row, _ = await _collision_rows(db, user_id)

    res = await client.patch(
        f"/api/tasks/{row.id}/schedule",
        headers=headers,
        json={"scheduled_date": (today_d - timedelta(days=1)).isoformat()},
    )

    assert res.status_code == 400, res.text
    assert "already has an occurrence" in res.json()["detail"]
    assert (await db.get(Task, row.id)).scheduled_date == today_d


async def test_soft_deleted_series_day_still_occupies_its_slot(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    row, _ = await _collision_rows(db, user_id)
    yesterday_row = [
        task
        for task in await _tasks(db, user_id)
        if task.scheduled_date == today_d - timedelta(days=1)
    ][0]
    await client.delete(f"/api/tasks/{yesterday_row.id}", headers=headers)

    res = await client.patch(
        f"/api/tasks/{row.id}/schedule",
        headers=headers,
        json={"scheduled_date": (today_d - timedelta(days=1)).isoformat()},
    )

    assert res.status_code == 400, res.text
    assert "already has an occurrence" in res.json()["detail"]


async def test_moving_an_occurrence_to_a_free_day_still_works(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    row, _ = await _collision_rows(db, user_id)
    free_day = today_d + timedelta(days=1)

    res = await client.patch(
        f"/api/tasks/{row.id}/schedule",
        headers=headers,
        json={"scheduled_date": free_day.isoformat()},
    )

    assert res.status_code == 200, res.text
    assert (await db.get(Task, row.id)).scheduled_date == free_day


# --- Rule edit: count budget and today's row ---------------------------------


async def test_rule_edit_preserves_the_remaining_count_budget(
    client, auth_and_user, db, monkeypatch
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    yesterday = today_d - timedelta(days=1)
    await _make_anchor(
        db, user_id, start_date=yesterday, watermark=yesterday - timedelta(days=1), count=3
    )
    assert await materialize_occurrences(db, user_id) == 2  # yesterday today
    rows = await _tasks(db, user_id)
    yesterday_row = next(row for row in rows if row.scheduled_date == yesterday)
    today_row = next(row for row in rows if row.scheduled_date == today_d)

    from app.domains.tasks.service import complete_task

    await complete_task(db, yesterday_row)  # one occurrence of the budget is spent

    res = await client.patch(
        f"/api/tasks/{today_row.id}",
        headers=headers,
        json={"repeat": {"freq": "daily", "count": 3}},
    )
    assert res.status_code == 200, res.text
    # Requested 3 total, one occurrence already created before the new anchor.
    assert (await _series_row(db, user_id)).count == 2

    tomorrow = today_d + timedelta(days=1)

    async def _tomorrow(_db, _user_id):
        return tomorrow

    monkeypatch.setattr("app.domains.tasks.materialization.today_helper", _tomorrow)
    assert await materialize_occurrences(db, user_id) == 1  # second remaining occurrence

    async def _day_after(_db, _user_id):
        return tomorrow + timedelta(days=1)

    monkeypatch.setattr("app.domains.tasks.materialization.today_helper", _day_after)
    assert await materialize_occurrences(db, user_id) == 0  # budget exhausted

    assert {row.scheduled_date for row in await _tasks(db, user_id)} == {
        yesterday,
        today_d,
        tomorrow,
    }


async def test_rule_edit_from_a_past_occurrence_creates_todays_row(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    yesterday = today_d - timedelta(days=1)
    mask = "".join("MTWTFSS"[day] if day == yesterday.weekday() else "-" for day in range(7))
    series = await _make_anchor(
        db,
        user_id,
        start_date=yesterday,
        watermark=today_d,
        freq="weekly",
        dow_mask=mask,
    )
    past_row = await _make_occurrence(db, user_id, series, yesterday)

    res = await client.patch(
        f"/api/tasks/{past_row.id}", headers=headers, json={"repeat": {"freq": "daily"}}
    )
    assert res.status_code == 200, res.text

    await materialize_occurrences(db, user_id)

    today_rows = [row for row in await _tasks(db, user_id) if row.scheduled_date == today_d]
    assert len(today_rows) == 1


# --- Hidden series undo: allowlisted columns only ----------------------------


async def test_restore_series_applies_only_allowlisted_anchor_columns(db, sample_user):
    from app.domains.tasks.service import restore_series

    today_d = await today_helper(db, sample_user.id)
    series = await _make_anchor(db, sample_user.id, start_date=today_d, watermark=today_d)

    await restore_series(
        db,
        series,
        {
            "freq": "weekly",
            "title": "Restored title",
            "user_id": "someone-else",
            "created_at": datetime.now(UTC),
        },
    )

    assert series.freq == "weekly"
    assert series.title == "Restored title"
    assert series.user_id == sample_user.id
