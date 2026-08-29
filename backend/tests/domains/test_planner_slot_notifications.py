from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_sync_slot_notifications_schedules_future_focus_without_past_lead(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Write",
        block_type="focus",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=now + timedelta(minutes=50),
    )
    db.add(block)
    await db.flush()

    await sync_slot_notifications(db, block, now=now)

    rows = (await db.execute(select(Notification).order_by(Notification.kind))).scalars().all()
    assert [(row.kind, row.send_at.replace(tzinfo=UTC)) for row in rows] == [
        ("focus_checkin", block.ends_at),
        ("slot_lead", block.starts_at - timedelta(minutes=10)),
        ("slot_start", block.starts_at),
    ]

    block.starts_at = now + timedelta(minutes=5)
    block.ends_at = now + timedelta(minutes=35)
    await sync_slot_notifications(db, block, now=now)
    rows = (await db.execute(select(Notification).order_by(Notification.kind))).scalars().all()
    assert [(row.kind, row.status) for row in rows] == [
        ("focus_checkin", "pending"),
        ("slot_lead", "cancelled"),
        ("slot_start", "pending"),
    ]


@pytest.mark.asyncio
async def test_snooze_then_cancel_reschedules_and_suppresses_slot_notifications(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import cancel_slot, snooze_slot, sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Plan",
        block_type="personal",
        source="manual",
        starts_at=now + timedelta(minutes=30),
        ends_at=now + timedelta(minutes=60),
    )
    db.add(block)
    await db.flush()
    await sync_slot_notifications(db, block, now=now)

    result = await snooze_slot(db, sample_user.id, block, now=now)
    assert block.starts_at.replace(tzinfo=UTC) == now + timedelta(minutes=40)
    assert block.ends_at.replace(tzinfo=UTC) == now + timedelta(minutes=70)
    assert block.snooze_count == 1
    assert result.recommend_replan is False
    start = await db.scalar(select(Notification).where(Notification.kind == "slot_start"))
    assert start.send_at.replace(tzinfo=UTC) == now + timedelta(minutes=40)

    await cancel_slot(db, sample_user.id, block, reason="Need to replan")
    assert block.status == "cancelled"
    assert block.cancellation_reason == "Need to replan"
    assert {row.status for row in (await db.execute(select(Notification))).scalars().all()} == {
        "cancelled"
    }


@pytest.mark.asyncio
async def test_resolving_a_slot_suppresses_its_pending_notifications(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import mark_session_done, sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Focus",
        block_type="focus",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=now + timedelta(minutes=50),
    )
    db.add(block)
    await db.flush()
    await sync_slot_notifications(db, block, now=now)

    await mark_session_done(db, sample_user.id, block)

    assert {row.status for row in (await db.execute(select(Notification))).scalars().all()} == {
        "cancelled"
    }


@pytest.mark.asyncio
async def test_device_actions_are_owner_scoped_and_accept_blank_focus_feedback(client, db):
    import bcrypt

    from app.core.models import User
    from app.domains.planner.models import TimeBlock
    from app.domains.wellbeing.models import WellbeingDevice

    user = User(email="device@example.com", password_hash="x", name="Device")
    db.add(user)
    await db.flush()
    secret = "test-secret"  # pragma: allowlist secret
    device = WellbeingDevice(
        user_id=user.id,
        name="Phone",
        token_hash=bcrypt.hashpw(secret.encode(), bcrypt.gensalt()).decode(),
    )
    block = TimeBlock(
        user_id=user.id,
        title="Focus",
        block_type="focus",
        source="manual",
        starts_at=datetime.now(UTC) + timedelta(minutes=30),
        ends_at=datetime.now(UTC) + timedelta(minutes=60),
    )
    db.add_all([device, block])
    await db.flush()
    headers = {"Authorization": f"Bearer {device.id}.{secret}"}

    today = await client.get("/api/planner/device/today", headers=headers)
    assert today.status_code == 200, today.text
    assert [item["id"] for item in today.json()] == [block.id]
    feedback = await client.post(
        f"/api/planner/device/slots/{block.id}/feedback", headers=headers, json={}
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["focus_rating"] is None
    assert feedback.json()["work_rating"] is None

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_secret = "other-test-secret"  # pragma: allowlist secret
    other_device = WellbeingDevice(
        user_id=other.id,
        name="Other phone",
        token_hash=bcrypt.hashpw(other_secret.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(other_device)
    await db.flush()
    blocked = await client.post(
        f"/api/planner/device/slots/{block.id}/snooze",
        headers={"Authorization": f"Bearer {other_device.id}.{other_secret}"},
    )
    assert blocked.status_code == 404
