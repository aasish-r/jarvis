from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.core.auth.service import decode_token
from app.core.models import User


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "inbox@example.com", "password": "secret123", "name": "Inbox"},  # noqa: S105  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.mark.asyncio
async def test_weekly_ready_is_visible_when_external_delivery_failed(db, sample_user):
    from app.domains.notifications.service import create_weekly_ready, list_inbox

    item = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")
    item.status = "failed"
    await db.flush()

    assert item in await list_inbox(db, sample_user.id)


@pytest.mark.asyncio
async def test_weekly_ready_creator_reuses_existing_item(db, sample_user):
    from app.domains.notifications.service import create_weekly_ready

    first = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")
    first.status = "failed"
    second = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")

    assert second.id == first.id
    assert second.status == "failed"


@pytest.mark.asyncio
async def test_next_day_reminder_is_visible_and_reused(db, sample_user):
    from app.domains.notifications.service import create_next_day_plan_ready, list_inbox

    first = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))
    first.read_at = date(2026, 8, 2)
    second = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))

    assert second.id == first.id
    assert second.read_at is None
    assert second in await list_inbox(db, sample_user.id)
    assert second.deep_link == "/planner?date=2026-08-03&from=journal&journal_date=2026-08-02"


@pytest.mark.asyncio
async def test_next_day_reminder_removes_earlier_unopened(db, sample_user):
    from sqlalchemy import select

    from app.domains.notifications.models import Notification
    from app.domains.notifications.service import create_next_day_plan_ready, list_inbox

    await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))
    latest = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 4))

    remaining = (
        (
            await db.execute(
                select(Notification).where(
                    Notification.user_id == sample_user.id,
                    Notification.kind == "next_day_plan",
                )
            )
        )
        .scalars()
        .all()
    )
    assert [item.id for item in remaining] == [latest.id]
    assert [item.id for item in await list_inbox(db, sample_user.id)] == [latest.id]


@pytest.mark.asyncio
async def test_next_day_reminder_removes_all_earlier_unopened(db, sample_user):
    from app.domains.notifications.service import create_next_day_plan_ready, list_inbox

    await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))
    await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 4))
    latest = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 5))

    assert [item.id for item in await list_inbox(db, sample_user.id)] == [latest.id]


@pytest.mark.asyncio
async def test_next_day_reminder_keeps_earlier_opened(db, sample_user):
    from app.domains.notifications.service import create_next_day_plan_ready, list_inbox

    opened = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))
    opened.read_at = datetime.now(UTC)
    await db.flush()
    latest = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 4))

    assert {item.id for item in await list_inbox(db, sample_user.id)} == {opened.id, latest.id}


@pytest.mark.asyncio
async def test_next_day_reminder_does_not_touch_other_kinds(db, sample_user):
    from app.domains.notifications.service import (
        create_next_day_plan_ready,
        create_weekly_ready,
        list_inbox,
    )

    weekly = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")
    latest = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 4))

    assert {item.id for item in await list_inbox(db, sample_user.id)} == {weekly.id, latest.id}


@pytest.mark.asyncio
async def test_inbox_returns_current_users_weekly_ready_item(client, auth_headers, db):
    from app.domains.notifications.service import create_weekly_ready

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    item = await create_weekly_ready(db, user_id, date(2026, 7, 27), "summary-id")

    response = await client.get("/api/notifications/inbox", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json() == [
        {
            "id": item.id,
            "kind": "weekly_reflection_ready",
            "title": "Weekly reflection",
            "body": "Your weekly reflection is ready.",
            "deep_link": "/journal?date=2026-08-02",
            "created_at": response.json()[0]["created_at"],
            "read_at": None,
        }
    ]


@pytest.mark.asyncio
async def test_mark_read_cannot_read_another_users_notification(
    client, auth_headers, db, sample_user
):
    from app.domains.notifications.service import create_weekly_ready

    other = User(email="other@example.com", password_hash="hash", name="Other")
    db.add(other)
    await db.flush()
    other_item = await create_weekly_ready(db, other.id, date(2026, 7, 27), "summary-id")

    response = await client.post(f"/api/notifications/{other_item.id}/read", headers=auth_headers)

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_mark_read_sets_only_read_at(client, auth_headers, db):
    from app.domains.notifications.service import create_weekly_ready

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    item = await create_weekly_ready(db, user_id, date(2026, 7, 27), "summary-id")
    item.status = "failed"
    await db.flush()

    response = await client.post(f"/api/notifications/{item.id}/read", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["read_at"] is not None
    assert item.status == "failed"


@pytest.mark.asyncio
async def test_dismissed_notification_is_removed_from_its_users_inbox(client, auth_headers, db):
    from app.domains.notifications.service import create_weekly_ready

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    item = await create_weekly_ready(db, user_id, date(2026, 7, 27), "summary-id")

    response = await client.post(f"/api/notifications/{item.id}/dismiss", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert (await client.get("/api/notifications/inbox", headers=auth_headers)).json() == []


@pytest.mark.asyncio
async def test_dismiss_cannot_remove_another_users_notification(
    client, auth_headers, db, sample_user
):
    from app.domains.notifications.service import create_weekly_ready

    item = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")

    response = await client.post(f"/api/notifications/{item.id}/dismiss", headers=auth_headers)

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_dismissing_an_already_dismissed_notification_succeeds(client, auth_headers, db):
    """A second tab still showing the item must be able to clear it (prod 2026-12-14)."""
    from app.domains.notifications.service import create_weekly_ready

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    item = await create_weekly_ready(db, user_id, date(2026, 7, 27), "summary-id")
    first = await client.post(f"/api/notifications/{item.id}/dismiss", headers=auth_headers)
    assert first.status_code == 200, first.text

    again = await client.post(f"/api/notifications/{item.id}/dismiss", headers=auth_headers)

    assert again.status_code == 200, again.text
    assert again.json()["id"] == item.id
    assert (await client.get("/api/notifications/inbox", headers=auth_headers)).json() == []
