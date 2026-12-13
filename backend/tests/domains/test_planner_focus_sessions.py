from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.domains.planner.service import create_focus_session

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "focus@example.com", "password": _TEST_PASSWORD, "name": "Focus User"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_start_focus_session_persists_an_active_focus_block(client, auth_and_user):
    headers, _ = auth_and_user

    response = await client.post("/api/planner/focus-sessions/start", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Focus session"
    assert body["block_type"] == "focus"
    assert body["status"] == "in_progress"
    assert body["ends_at"] is None


async def test_time_block_status_allows_an_active_focus_session(db, sample_user):
    from app.domains.planner.models import TimeBlock

    db.add(
        TimeBlock(
            user_id=sample_user.id,
            title="Focus session",
            block_type="focus",
            source="manual",
            starts_at=datetime.now(UTC),
            status="in_progress",
        )
    )
    await db.flush()

    db.add(
        TimeBlock(
            user_id=sample_user.id,
            title="Invalid session",
            block_type="focus",
            source="manual",
            starts_at=datetime.now(UTC),
            status="not_a_status",
        )
    )
    with pytest.raises(IntegrityError):
        await db.flush()


async def test_duplicate_start_returns_the_existing_active_session(client, auth_and_user):
    headers, _ = auth_and_user
    started = await client.post("/api/planner/focus-sessions/start", headers=headers)

    duplicate = await client.post("/api/planner/focus-sessions/start", headers=headers)

    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["id"] == started.json()["id"]
    assert duplicate.json()["ends_at"] is None


async def test_day_list_includes_the_active_focus_session(client, db, auth_and_user):
    from app.core.time import today as today_helper

    headers, user_id = auth_and_user
    started = await client.post("/api/planner/focus-sessions/start", headers=headers)
    local_day = await today_helper(db, user_id)

    listed = await client.get(
        "/api/planner/day",
        headers=headers,
        params={"date": local_day.isoformat()},
    )

    assert listed.status_code == 200, listed.text
    assert [slot["id"] for slot in listed.json()["scheduled_blocks"]] == [started.json()["id"]]


async def test_finish_focus_session_stores_server_end_time_and_allows_checkin(
    client, auth_and_user
):
    headers, _ = auth_and_user
    started = await client.post("/api/planner/focus-sessions/start", headers=headers)

    finished = await client.post(
        f"/api/planner/focus-sessions/{started.json()['id']}/finish", headers=headers
    )

    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "done"
    assert finished.json()["ends_at"] is not None
    checkin = await client.post(
        f"/api/planner/slots/{started.json()['id']}/feedback", headers=headers, json={}
    )
    assert checkin.status_code == 200, checkin.text


async def test_finish_rejects_unknown_other_users_and_non_running_slots(client, auth_and_user):
    headers, _ = auth_and_user
    started = await client.post("/api/planner/focus-sessions/start", headers=headers)
    slot_id = started.json()["id"]

    unknown = await client.post("/api/planner/focus-sessions/missing/finish", headers=headers)
    assert unknown.status_code == 404
    other = await client.post(
        "/api/auth/register",
        json={"email": "other-focus@example.com", "password": _TEST_PASSWORD, "name": "Other"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    assert (
        await client.post(f"/api/planner/focus-sessions/{slot_id}/finish", headers=other_headers)
    ).status_code == 404

    assert (
        await client.post(f"/api/planner/focus-sessions/{slot_id}/finish", headers=headers)
    ).status_code == 200
    assert (
        await client.post(f"/api/planner/focus-sessions/{slot_id}/finish", headers=headers)
    ).status_code == 409


async def test_in_progress_focus_sessions_do_not_schedule_notifications(client, db, auth_and_user):
    from app.domains.notifications.models import Notification

    headers, _ = auth_and_user
    response = await client.post("/api/planner/focus-sessions/start", headers=headers)

    # The silent ``focus_window`` sync (#557) is not a reminder.
    notifications = (
        (await db.execute(select(Notification).where(Notification.kind != "focus_window")))
        .scalars()
        .all()
    )
    assert response.status_code == 200, response.text
    assert notifications == []


async def test_undo_start_focus_deletes_the_session_cancels_reminders_and_emits_day_effect(
    db, sample_user
):
    from app.core.effects import begin_effects, drain_effects
    from app.core.time import to_local, user_tz
    from app.domains.notifications.models import Notification
    from app.domains.notifications.service import schedule
    from app.domains.planner.service import get_slot, start_focus_session, undo_start_focus

    tz = await user_tz(db, sample_user.id)
    block, created = await start_focus_session(db, sample_user.id)
    assert created
    local_day = to_local(block.starts_at, tz).date()
    await schedule(
        db,
        sample_user.id,
        kind="slot_lead",
        title="Focus session",
        body="Upcoming slot",
        deep_link=f"/planner?slot_id={block.id}",
        send_at=datetime.now(UTC) + timedelta(minutes=10),
        ref_id=block.id,
    )

    begin_effects()
    undone = await undo_start_focus(db, sample_user.id, block.id)
    effects = drain_effects()

    assert undone is True
    assert await get_slot(db, sample_user.id, block.id) is None
    notifications = (
        await db.execute(
            select(Notification.kind, Notification.status).where(
                Notification.kind != "focus_window"
            )
        )
    ).all()
    assert notifications == [("slot_lead", "cancelled")]
    # The forward start declares the day; the inverse declares the same slice and
    # nothing more, so the client cache reconciles after the undo.
    assert effects == [f"dayPlan:{local_day.isoformat()}"]


async def test_undo_start_focus_is_a_noop_for_unknown_finished_and_planned_blocks(db, sample_user):
    from app.core.effects import begin_effects, drain_effects
    from app.domains.planner.service import get_slot, undo_start_focus

    begin_effects()
    assert await undo_start_focus(db, sample_user.id, "missing-slot") is False
    assert drain_effects() == []

    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    done = await create_focus_session(
        db, sample_user.id, {"duration_minutes": 60, "ends_at": now}, now=now
    )
    planned = await create_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "starts_at": now + timedelta(hours=1)}, now=now
    )
    assert (done.status, planned.status) == ("done", "planned")

    begin_effects()
    assert await undo_start_focus(db, sample_user.id, done.id) is False
    assert await undo_start_focus(db, sample_user.id, planned.id) is False
    assert drain_effects() == []
    assert await get_slot(db, sample_user.id, done.id) is not None
    assert await get_slot(db, sample_user.id, planned.id) is not None


async def test_create_focus_session_logs_an_ended_window_as_done(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    block = await create_focus_session(
        db,
        sample_user.id,
        {
            "duration_minutes": 60,
            "ends_at": now,
            "title": "Writing",
        },
        now=now,
    )

    assert block.status == "done"
    assert block.block_type == "focus"
    assert block.title == "Writing"
    assert block.ends_at is not None
    assert block.ends_at - block.starts_at == timedelta(minutes=60)
    assert block.starts_at.replace(tzinfo=UTC) == now - timedelta(minutes=60)


async def test_create_focus_session_schedules_a_future_window_as_planned(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    block = await create_focus_session(
        db,
        sample_user.id,
        {
            "duration_minutes": 45,
            "starts_at": now + timedelta(hours=1),
        },
        now=now,
    )

    assert block.status == "planned"
    assert block.ends_at is not None
    assert block.ends_at - block.starts_at == timedelta(minutes=45)


async def test_create_focus_session_with_two_past_times_is_done(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    block = await create_focus_session(
        db,
        sample_user.id,
        {
            "starts_at": now - timedelta(hours=2),
            "ends_at": now - timedelta(hours=1),
        },
        now=now,
    )

    assert block.status == "done"
    assert block.ends_at - block.starts_at == timedelta(minutes=60)


async def test_create_focus_session_with_only_a_duration_starts_now(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    block = await create_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=now)

    # "Start a 30 minute focus session" is the running session (#577): Finish,
    # the chips and Jarvis all read the one in_progress block.
    assert block.status == "in_progress"
    assert block.starts_at.replace(tzinfo=UTC) == now
    assert block.ends_at - block.starts_at == timedelta(minutes=30)


async def test_a_focus_session_started_from_chat_is_the_running_one_and_finishes(
    client, db, auth_and_user
):
    """Phone P10 (#577): a session made with a length starts now, reads as the
    running session, and the device Finish route ends it."""
    from app.domains.planner.service import get_running_focus

    headers, user_id = auth_and_user
    block = await create_focus_session(db, user_id, {"duration_minutes": 25})
    await db.commit()

    running = await get_running_focus(db, user_id)
    assert running is not None and running.id == block.id

    finished = await client.post(f"/api/planner/focus-sessions/{block.id}/finish", headers=headers)
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "done"
    db.expire_all()
    assert await get_running_focus(db, user_id) is None


async def test_create_focus_session_now_keeps_an_already_running_session_alone(db, sample_user):
    from app.domains.planner.service import get_running_focus, start_focus_session

    running, _ = await start_focus_session(db, sample_user.id)
    block = await create_focus_session(db, sample_user.id, {"duration_minutes": 25})

    assert block.status == "planned"
    assert (await get_running_focus(db, sample_user.id)).id == running.id


async def test_create_focus_session_rejects_a_window_shorter_than_its_duration(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="not the 60 minutes"):
        await create_focus_session(
            db,
            sample_user.id,
            {
                "duration_minutes": 60,
                "starts_at": now - timedelta(minutes=30),
                "ends_at": now,
            },
            now=now,
        )


async def test_create_focus_session_rejects_an_unusable_window(db, sample_user):
    now = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="Give a duration"):
        await create_focus_session(db, sample_user.id, {}, now=now)
    with pytest.raises(ValueError, match="end after it starts"):
        await create_focus_session(
            db,
            sample_user.id,
            {"duration_minutes": 30, "starts_at": now, "ends_at": now - timedelta(hours=1)},
            now=now,
        )
    with pytest.raises(ValueError, match="1 minute and 24 hours"):
        await create_focus_session(db, sample_user.id, {"duration_minutes": 0}, now=now)


async def test_slot_update_rejects_a_null_end_time(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-09-05T09:00:00",
            "ends_at": "2026-09-05T10:00:00",
        },
    )

    updated = await client.patch(
        f"/api/planner/slots/{created.json()['id']}", headers=headers, json={"ends_at": None}
    )

    assert updated.status_code == 400, updated.text


# --- Links tasks on a running session (#335) -------------------------------


async def _make_task(db, user_id, title: str, life_area: str = "personal"):
    from app.domains.tasks.models import Task

    task = Task(user_id=user_id, title=title, status="confirmed", life_area=life_area)
    db.add(task)
    await db.flush()
    return task


async def test_start_focus_with_tasks_attaches_them_without_inventing_a_window(db, sample_user):
    from app.core.effects import begin_effects, drain_effects
    from app.core.time import today as today_helper
    from app.domains.planner.service import get_slot, start_focus_session

    personal = await _make_task(db, sample_user.id, "Trip planning")
    work = await _make_task(db, sample_user.id, "MR review", life_area="work")
    begin_effects()

    block, created = await start_focus_session(db, sample_user.id, task_ids=[personal.id, work.id])
    effects = drain_effects()

    assert created is True
    assert block.status == "in_progress"
    assert block.ends_at is None
    # The session keeps its own declared identity: title and life area are not
    # re-derived from the tasks (the incident's set spans work and personal).
    assert block.title == "Focus session"
    assert block.life_area == "personal"
    stored = await get_slot(db, sample_user.id, block.id)
    assert {task.id for task in stored.tasks} == {personal.id, work.id}
    day = await today_helper(db, sample_user.id)
    for task in (personal, work):
        assert task.scheduled_date == day
        assert task.status == "scheduled"
    # Attaching tasks must declare the tasks cache stale as well as the day.
    assert f"dayPlan:{day.isoformat()}" in effects
    assert "tasks" in effects


async def test_start_focus_again_with_tasks_adds_them_to_the_running_session(db, sample_user):
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import start_focus_session

    first = await _make_task(db, sample_user.id, "Trip planning")
    second = await _make_task(db, sample_user.id, "Jarvis money improvements")
    running, created = await start_focus_session(db, sample_user.id, task_ids=[first.id])
    assert created is True

    same, created_again = await start_focus_session(
        db, sample_user.id, task_ids=[first.id, second.id]
    )

    assert created_again is False
    assert same.id == running.id
    in_progress = list(
        await db.scalars(
            select(TimeBlock).where(
                TimeBlock.user_id == sample_user.id, TimeBlock.status == "in_progress"
            )
        )
    )
    assert [block.id for block in in_progress] == [running.id]
    await db.refresh(same, ["tasks"])
    assert {task.id for task in same.tasks} == {first.id, second.id}
    assert same.title == "Focus session"
    assert same.ends_at is None


async def test_update_running_session_task_links_keep_title_and_life_area(db, sample_user):
    from app.domains.planner.service import get_slot, start_focus_session, update_slot

    personal = await _make_task(db, sample_user.id, "Trip planning")
    work = await _make_task(db, sample_user.id, "MR review", life_area="work")
    block, _ = await start_focus_session(db, sample_user.id)

    updated = await update_slot(db, sample_user.id, block, {"task_ids": [personal.id, work.id]})

    assert updated.status == "in_progress"
    assert updated.ends_at is None
    assert updated.title == "Focus session"
    assert updated.life_area == "personal"
    stored = await get_slot(db, sample_user.id, block.id)
    assert {task.id for task in stored.tasks} == {personal.id, work.id}


async def test_update_running_session_links_the_incident_mixed_set(db, sample_user):
    """The exact 2026-10-31 set: two personal tasks and one work task (#335)."""
    from app.domains.planner.service import get_slot, start_focus_session, update_slot

    trip = await _make_task(db, sample_user.id, "Trip planning")
    money = await _make_task(db, sample_user.id, "Jarvis money improvements")
    review = await _make_task(db, sample_user.id, "MR review comments address", life_area="work")
    block, _ = await start_focus_session(db, sample_user.id)

    updated = await update_slot(
        db, sample_user.id, block, {"task_ids": [trip.id, money.id, review.id]}
    )

    assert updated.status == "in_progress"
    assert updated.ends_at is None
    assert updated.title == "Focus session"
    assert updated.life_area == "personal"
    stored = await get_slot(db, sample_user.id, block.id)
    assert {task.id for task in stored.tasks} == {trip.id, money.id, review.id}


async def test_update_running_session_rejects_an_end_time(db, sample_user):
    """Finish alone stamps the end; the generic slot update refuses to close it."""
    from app.domains.planner.service import start_focus_session, update_slot

    block, _ = await start_focus_session(db, sample_user.id)

    with pytest.raises(ValueError, match="Finish the focus session"):
        await update_slot(db, sample_user.id, block, {"ends_at": datetime.now(UTC)})


# --- Resolved work is never un-crossed by a slot write ----------------------
#
# Production 2026-11-04: editing a focus session re-mirrored the slot's day onto
# its linked tasks, and the implicit `schedule_task` moved a `done` task back to
# `scheduled` — recreating the crossed-off task as an open card beside the
# crossed-off copy. The date mirror (D-14) only ever moves work that is still
# open; resolved and deleted rows are linked but never re-dated.


async def _make_done_task(db, user_id, title: str):
    from app.domains.tasks.models import Task

    task = Task(
        user_id=user_id,
        title=title,
        status="done",
        completed_at=datetime.now(UTC).replace(tzinfo=None),
        scheduled_date=(datetime.now(UTC) - timedelta(days=1)).date(),
    )
    db.add(task)
    await db.flush()
    return task


async def test_start_focus_with_a_completed_task_keeps_it_done(db, sample_user):
    from app.domains.planner.service import start_focus_session

    task = await _make_done_task(db, sample_user.id, "Order fish food dispenser")
    completed_at = task.completed_at
    scheduled_date = task.scheduled_date

    block, created = await start_focus_session(db, sample_user.id, task_ids=[task.id])

    assert created is True
    assert block.tasks, "the task is still linked to the session"
    assert task.status == "done"
    assert task.completed_at == completed_at
    assert task.scheduled_date == scheduled_date


async def test_linking_a_completed_task_to_a_running_session_keeps_it_done(db, sample_user):
    from app.domains.planner.service import start_focus_session, update_slot

    task = await _make_done_task(db, sample_user.id, "Order fish food dispenser")
    block, _ = await start_focus_session(db, sample_user.id, task_ids=[])

    await update_slot(db, sample_user.id, block, {"task_ids": [task.id]})

    assert task.status == "done"
    assert task.completed_at is not None


async def test_moving_a_session_does_not_reopen_its_completed_tasks(db, sample_user):
    """The 2026-11-04 reopen: a slot PATCH re-mirrored the day onto a done task."""
    from app.domains.planner.service import start_focus_session, update_slot

    open_task = await _make_task(db, sample_user.id, "Trip planning")
    done_task = await _make_done_task(db, sample_user.id, "Order fish food dispenser")
    block, _ = await start_focus_session(db, sample_user.id, task_ids=[open_task.id, done_task.id])
    assert open_task.status == "scheduled"

    await update_slot(
        db, sample_user.id, block, {"starts_at": datetime.now(UTC) + timedelta(days=2)}
    )

    assert done_task.status == "done"
    assert done_task.completed_at is not None
    # ...while the open task still follows the session's new day.
    assert open_task.status == "scheduled"
