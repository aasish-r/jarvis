"""Tests for the device-token planner routes the Android Today tab uses (#141).

Covers:
1. GET /device/tasks returns due tasks with their life area.
2. GET /device/tasks is owner-scoped and excludes completed/deleted/not-due rows.
3. POST /device/slots/{id}/complete marks a slot done without a Conversation message.
4. POST /device/slots/{id}/complete is owner-scoped and rejects an already-done slot.
5. POST /device/tasks creates a task from the Today tab's "+ Add task".
6. All three routes reject a missing/invalid device token.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import bcrypt
import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task
from app.domains.wellbeing.models import WellbeingDevice


async def _device_for(db, user: User, secret: str, name: str = "Phone") -> WellbeingDevice:
    device = WellbeingDevice(
        user_id=user.id,
        name=name,
        token_hash=bcrypt.hashpw(secret.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    return device


def _headers(device: WellbeingDevice, secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {device.id}.{secret}"}


# ---------------------------------------------------------------------------
# 1. Device tasks read — happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_tasks_returns_due_tasks_with_life_area(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = date.today()
    due_work = Task(
        user_id=sample_user.id,
        title="Ship the report",
        reference_number=1001,
        priority=1,
        life_area="work",
        due_date=today_d,
        status="confirmed",
    )
    unscheduled_personal = Task(
        user_id=sample_user.id,
        title="Call mum",
        reference_number=1002,
        priority=2,
        life_area="personal",
        status="confirmed",
    )
    overdue = Task(
        user_id=sample_user.id,
        title="Renew passport",
        reference_number=1003,
        priority=3,
        life_area="personal",
        due_date=today_d - timedelta(days=2),
        status="confirmed",
    )
    db.add_all([due_work, unscheduled_personal, overdue])
    await db.flush()

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    body = res.json()
    by_title = {t["title"]: t for t in body}
    assert set(by_title) == {"Ship the report", "Call mum", "Renew passport"}
    assert by_title["Ship the report"]["life_area"] == "work"
    assert by_title["Call mum"]["life_area"] == "personal"
    # Priority 1 first, then priority 2, then overdue priority 3.
    assert [t["title"] for t in body] == ["Ship the report", "Call mum", "Renew passport"]


# ---------------------------------------------------------------------------
# 2. Device tasks read — scoping and exclusions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_tasks_is_owner_scoped_and_excludes_ineligible(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="other-device@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    today_d = date.today()
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="Mine",
                reference_number=1001,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Already done",
                reference_number=1002,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="done",
                completed_at=datetime.now(UTC),
            ),
            Task(
                user_id=sample_user.id,
                title="Future",
                reference_number=1003,
                priority=1,
                life_area="work",
                due_date=today_d + timedelta(days=5),
                status="scheduled",
                scheduled_date=today_d + timedelta(days=5),
            ),
            Task(
                user_id=sample_user.id,
                title="Soft deleted",
                reference_number=1004,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
                deleted_at=datetime.now(UTC),
            ),
            Task(
                user_id=other.id,
                title="Not mine",
                reference_number=1001,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
            ),
        ]
    )
    await db.flush()

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    assert [t["title"] for t in res.json()] == ["Mine"]


# ---------------------------------------------------------------------------
# 3. Device complete — happy path, no Conversation message
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_complete_marks_slot_done_without_conversation_message(
    client, db, sample_user
):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    block = TimeBlock(
        user_id=sample_user.id,
        title="Write the memo",
        block_type="task",
        source="manual",
        starts_at=datetime.now(UTC),
        ends_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(block)
    await db.flush()

    res = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["slot"]["id"] == block.id
    assert body["slot"]["status"] == "done"
    assert body["done_today"] == 1
    assert body["planned_today"] == 1

    await db.refresh(block)
    assert block.status == "done"

    # Completing via the device writes no Conversation turn/message.
    from app.domains.conversation.models import Conversation, Message

    conversations = (await db.execute(select(Conversation))).scalars().all()
    assert conversations == []
    messages = (await db.execute(select(Message))).scalars().all()
    assert messages == []


# ---------------------------------------------------------------------------
# 4. Device complete — scoping and conflict
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_complete_is_owner_scoped_and_rejects_second_complete(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="complete-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_secret = "other-secret"  # pragma: allowlist secret
    other_device = await _device_for(db, other, other_secret, name="Other phone")

    block = TimeBlock(
        user_id=sample_user.id,
        title="Focus",
        block_type="focus",
        source="manual",
        starts_at=datetime.now(UTC),
        ends_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(block)
    await db.flush()

    # Another user's device cannot complete it.
    blocked = await client.post(
        f"/api/planner/device/slots/{block.id}/complete",
        headers=_headers(other_device, other_secret),
    )
    assert blocked.status_code == 404

    # The owner can, once.
    ok = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert ok.status_code == 200, ok.text

    again = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert again.status_code == 409


# ---------------------------------------------------------------------------
# 5. Device task creation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_create_task_creates_for_device_user(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = date.today()
    res = await client.post(
        "/api/planner/device/tasks",
        headers=_headers(device, secret),
        json={
            "title": "Buy milk",
            "life_area": "personal",
            "due_date": today_d.isoformat(),
            "estimated_minutes": 15,
            "effort_category": "errand",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["title"] == "Buy milk"
    assert body["life_area"] == "personal"
    assert body["due_date"] == today_d.isoformat()
    assert body["status"] == "confirmed"

    task = await db.scalar(select(Task).where(Task.id == body["id"]))
    assert task is not None
    assert task.user_id == sample_user.id

    # The new task shows up in the device tasks read.
    listing = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert [t["title"] for t in listing.json()] == ["Buy milk"]


@pytest.mark.asyncio
async def test_device_create_task_uses_the_create_seam_defaults_and_effects(
    client, db, sample_user
):
    """The device route goes through the tasks create dispatcher: it gets the
    dispatcher's status default, declares the ``tasks`` Effect, and writes no
    audit row (``record_audit=False``)."""
    from app.domains.audit.models import AiAuditLog

    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    res = await client.post(
        "/api/planner/device/tasks",
        headers=_headers(device, secret),
        json={"title": "Walk the dog"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["status"] == "confirmed"

    effects = res.headers.get("x-data-effects", "").split(",")
    assert "tasks" in effects

    audits = (
        (await db.execute(select(AiAuditLog).where(AiAuditLog.action_type == "task_action:create")))
        .scalars()
        .all()
    )
    assert list(audits) == []


# ---------------------------------------------------------------------------
# 6. Auth — all routes reject a missing/invalid device token
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_routes_require_a_valid_token(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    await _device_for(db, sample_user, secret)

    no_auth = [
        await client.get("/api/planner/device/tasks"),
        await client.post("/api/planner/device/tasks", json={"title": "x"}),
        await client.post("/api/planner/device/slots/whatever/complete"),
    ]
    assert all(r.status_code in (401, 403) for r in no_auth), [r.status_code for r in no_auth]

    bad_token = [
        await client.get(
            "/api/planner/device/tasks", headers={"Authorization": "Bearer not-a-real-token"}
        ),
        await client.post(
            "/api/planner/device/tasks",
            headers={"Authorization": "Bearer not-a-real-token"},
            json={"title": "x"},
        ),
        await client.post(
            "/api/planner/device/slots/whatever/complete",
            headers={"Authorization": "Bearer not-a-real-token"},
        ),
    ]
    assert all(r.status_code == 401 for r in bad_token), [r.status_code for r in bad_token]
