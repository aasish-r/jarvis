import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_sync_slot_notifications_schedules_future_focus_without_past_lead(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import CHECKIN_GRACE_MINUTES, sync_slot_notifications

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
        ("focus_checkin", block.ends_at.replace(tzinfo=UTC) + timedelta(minutes=10)),
        ("slot_lead", block.starts_at - timedelta(minutes=10)),
        ("slot_start", block.starts_at),
    ]
    assert CHECKIN_GRACE_MINUTES == 10
    checkin = next(row for row in rows if row.kind == "focus_checkin")
    assert checkin.deep_link == f"/planner?slot_id={block.id}&action=resolve"
    assert checkin.payload["title"] == "Time's up on Write"
    window, _, question = checkin.payload["body"].partition(" · ")
    assert re.fullmatch(r"\d{2}:\d{2}\u2013\d{2}:\d{2}", window)
    assert question == "How did it go? Tap to decide."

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
async def test_a_retired_task_checkin_row_is_cancelled_by_the_next_sync(db, sample_user):
    """``task_checkin`` is retired: a pending row from before the slot-type
    collapse must not survive a later sync for the same block."""
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import schedule, sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Inbox zero",
        block_type="focus",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=now + timedelta(minutes=50),
    )
    db.add(block)
    await db.flush()
    await schedule(
        db,
        sample_user.id,
        kind="task_checkin",
        send_at=block.ends_at + timedelta(minutes=10),
        title="Time's up",
        body="How did it go?",
        deep_link=f"/planner?slot_id={block.id}&action=resolve",
        ref_id=block.id,
    )

    await sync_slot_notifications(db, block, now=now)

    rows = (await db.execute(select(Notification))).scalars().all()
    assert ("task_checkin", "cancelled") in {(row.kind, row.status) for row in rows}
    assert any(row.kind == "focus_checkin" and row.status == "pending" for row in rows)


@pytest.mark.asyncio
async def test_checkin_copy_uses_local_start_and_end_times(db, sample_user):
    """The body reads the block's wall-clock times, not UTC (#209)."""
    from app.core.time import user_tz
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import sync_slot_notifications

    tz = await user_tz(db, sample_user.id)
    now = datetime.now(UTC)
    starts_at = now + timedelta(hours=2)
    ends_at = starts_at + timedelta(minutes=45)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(block)
    await db.flush()

    await sync_slot_notifications(db, block, now=now)

    checkin = await db.scalar(select(Notification).where(Notification.kind == "focus_checkin"))
    expected_start = starts_at.astimezone(tz).strftime("%H:%M")
    expected_end = ends_at.astimezone(tz).strftime("%H:%M")
    assert checkin.payload["body"] == (
        f"{expected_start}\u2013{expected_end} · How did it go? Tap to decide."
    )


@pytest.mark.asyncio
async def test_no_checkin_for_non_plannable_blocks_or_missing_end(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import sync_slot_notifications

    now = datetime.now(UTC)
    meeting_block = TimeBlock(
        user_id=sample_user.id,
        title="Lunch",
        block_type="meeting",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=now + timedelta(minutes=50),
    )
    open_ended = TimeBlock(
        user_id=sample_user.id,
        title="Open ended",
        block_type="focus",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=None,
    )
    db.add_all([meeting_block, open_ended])
    await db.flush()

    for block in (meeting_block, open_ended):
        await sync_slot_notifications(db, block, now=now)

    checkin_kinds = {
        row.kind
        for row in (await db.execute(select(Notification))).scalars().all()
        if row.kind.endswith("_checkin")
    }
    assert checkin_kinds == set()


@pytest.mark.asyncio
async def test_terminal_block_states_cancel_pending_checkins(db, sample_user):
    """Done, cancelled and in-progress blocks carry no pending check-in (#209)."""
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import (
        cancel_slot,
        mark_session_done,
        sync_slot_notifications,
    )

    now = datetime.now(UTC)

    def _focus_block(**overrides) -> TimeBlock:
        values = {
            "user_id": sample_user.id,
            "title": "Email",
            "block_type": "focus",
            "source": "manual",
            "starts_at": now + timedelta(minutes=20),
            "ends_at": now + timedelta(minutes=50),
        }
        values.update(overrides)
        return TimeBlock(**values)

    done = _focus_block(title="Done focus")
    cancelled = _focus_block(title="Cancelled focus")
    in_progress = _focus_block(
        title="Running focus", status="in_progress", starts_at=now - timedelta(minutes=10)
    )
    db.add_all([done, cancelled, in_progress])
    await db.flush()

    for block in (done, cancelled, in_progress):
        await sync_slot_notifications(db, block, now=now)
    await mark_session_done(db, sample_user.id, done)
    await cancel_slot(db, sample_user.id, cancelled, reason="Need to replan")

    pending = {
        (row.kind, row.ref_id)
        for row in (await db.execute(select(Notification))).scalars().all()
        if row.status == "pending"
    }
    assert not {kind for kind, _ in pending if kind.endswith("_checkin")}


@pytest.mark.asyncio
async def test_snooze_then_cancel_reschedules_and_suppresses_slot_notifications(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import cancel_slot, snooze_slot, sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Plan",
        block_type="meeting",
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
async def test_resolving_an_item_cancels_its_pending_checkins(db, sample_user):
    """A resolved item has no check-in left to send (#209, ADR-0035)."""
    from app.domains.coaching.resolve import resolve_item
    from app.domains.notifications.models import Notification
    from app.domains.planner.models import TimeBlock
    from app.domains.planner.service import sync_slot_notifications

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
    db.add(
        Notification(
            user_id=sample_user.id,
            kind="task_checkin",
            payload={"title": "Write", "body": "How did it go?"},
            deep_link="/planner?slot_id=x&action=resolve",
            send_at=now + timedelta(minutes=60),
            ref_id=block.id,
        )
    )
    await db.flush()

    await resolve_item(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        outcome="dropped",
        reason="capacity",
    )

    pending_kinds = {
        row.kind
        for row in (await db.execute(select(Notification))).scalars().all()
        if row.status == "pending"
    }
    assert "focus_checkin" not in pending_kinds
    assert "task_checkin" not in pending_kinds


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
    # Anchor the block inside the user's local day. A fixed "now + 30 min"
    # offset rolls past local midnight on a late run (CI at 18:00 UTC is 23:30
    # in the user's timezone), so the device "today" read correctly excluded
    # the block and this test failed with no product bug.
    from app.core.time import day_bounds
    from app.core.time import today as local_today

    local_day_start, _ = await day_bounds(db, user.id, await local_today(db, user.id))
    block = TimeBlock(
        user_id=user.id,
        title="Focus",
        block_type="focus",
        source="manual",
        starts_at=local_day_start + timedelta(hours=9),
        ends_at=local_day_start + timedelta(hours=10),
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
