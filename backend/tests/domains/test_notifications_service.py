from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError


@pytest.mark.asyncio
async def test_notification_tables_exist(db):
    tables = await db.run_sync(lambda sync: inspect(sync.bind).get_table_names())
    assert "notification_channels" in tables
    assert "notifications" in tables


@pytest.mark.asyncio
async def test_notification_channel_token_is_unique_per_user(db, sample_user):
    from app.domains.notifications.models import NotificationChannel

    db.add_all(
        [
            NotificationChannel(user_id=sample_user.id, kind="web_push", token="t1"),
            NotificationChannel(user_id=sample_user.id, kind="web_push", token="t1"),
        ]
    )
    with pytest.raises(IntegrityError):
        await db.flush()


@pytest.mark.asyncio
async def test_schedule_creates_pending_row(db, sample_user):
    from app.domains.notifications.service import schedule

    notification = await schedule(
        db,
        sample_user.id,
        kind="pre_session_nudge",
        title="t",
        body="b",
        deep_link="/planner",
        send_at=datetime.now(UTC) + timedelta(minutes=2),
    )

    assert notification.status == "pending"
    assert notification.payload == {"title": "t", "body": "b"}


@pytest.mark.asyncio
async def test_schedule_upserts_on_same_kind_and_ref_id(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.notifications.service import schedule

    first = await schedule(
        db,
        sample_user.id,
        kind="k",
        title="a",
        body="b",
        deep_link="/p",
        send_at=datetime.now(UTC),
        ref_id="r1",
    )
    second = await schedule(
        db,
        sample_user.id,
        kind="k",
        title="a2",
        body="b2",
        deep_link="/p2",
        send_at=datetime.now(UTC),
        ref_id="r1",
    )

    rows = (
        (await db.execute(select(Notification).where(Notification.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert first.id == second.id
    assert len(rows) == 1
    assert second.status == "pending"
    assert second.payload == {"title": "a2", "body": "b2"}
    assert second.deep_link == "/p2"


@pytest.mark.asyncio
async def test_cancel_by_ref_flips_pending_only(db, sample_user):
    from app.domains.notifications.service import cancel_by_ref, schedule

    await schedule(
        db,
        sample_user.id,
        kind="k",
        title="t",
        body="b",
        deep_link="/p",
        send_at=datetime.now(UTC),
        ref_id="r1",
    )

    assert await cancel_by_ref(db, sample_user.id, "k", "r1") == 1
    assert await cancel_by_ref(db, sample_user.id, "k", "r1") == 0


@pytest.mark.asyncio
async def test_send_now_uses_send_at_now(db, sample_user):
    from app.domains.notifications.service import send_now

    notification = await send_now(
        db,
        sample_user.id,
        kind="post_session_ping",
        title="t",
        body="b",
        deep_link="/p",
    )

    assert notification.status == "pending"
    assert abs((datetime.now(UTC) - notification.send_at).total_seconds()) < 5


@pytest.mark.asyncio
async def test_enroll_channel_upserts_on_user_token(db, sample_user):
    from app.domains.notifications.service import enroll_channel, list_channels

    first = await enroll_channel(
        db, sample_user.id, kind="web_push", token="sub-1", platform="chrome-mac"
    )
    second = await enroll_channel(
        db, sample_user.id, kind="web_push", token="sub-1", platform="chrome-mac"
    )

    channels = await list_channels(db, sample_user.id)

    assert first.id == second.id
    assert [channel.token for channel in channels] == ["sub-1"]
