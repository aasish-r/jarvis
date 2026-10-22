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

    notifications = (await db.execute(select(Notification))).scalars().all()
    assert response.status_code == 200, response.text
    assert notifications == []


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

    assert block.status == "planned"
    assert block.starts_at.replace(tzinfo=UTC) == now
    assert block.ends_at - block.starts_at == timedelta(minutes=30)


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
