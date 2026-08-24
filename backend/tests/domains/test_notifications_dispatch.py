from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select


async def _seed_pending(
    db, sample_user, send_at=None, channels: bool = True, kind="pre_session_nudge"
):
    from app.domains.notifications.models import NotificationChannel
    from app.domains.notifications.service import schedule

    notification = await schedule(
        db,
        sample_user.id,
        kind=kind,
        title="t",
        body="b",
        deep_link="/planner",
        send_at=send_at or datetime.now(UTC),
    )
    if channels:
        db.add(
            NotificationChannel(
                user_id=sample_user.id,
                kind="web_push",
                token='{"endpoint":"https://x","keys":{"p256dh":"a","auth":"b"}}',
            )
        )
        await db.flush()
    return notification


@pytest.mark.asyncio
async def test_dispatch_marks_sent_when_any_channel_succeeds(db, sample_user):
    from app.domains.notifications import dispatch

    notification = await _seed_pending(db, sample_user)
    with patch.object(dispatch.web_push, "send", AsyncMock()):
        await dispatch.dispatch_due(db)
    await db.refresh(notification)
    assert notification.status == "sent"
    assert notification.sent_at is not None


@pytest.mark.asyncio
async def test_dispatch_marks_failed_when_all_channels_fail(db, sample_user):
    from app.domains.notifications import dispatch

    notification = await _seed_pending(db, sample_user)
    with patch.object(dispatch.web_push, "send", AsyncMock(side_effect=RuntimeError("boom"))):
        await dispatch.dispatch_due(db)
    await db.refresh(notification)
    assert notification.status == "failed"


@pytest.mark.asyncio
async def test_dispatch_sends_to_linked_telegram_without_web_push(db, sample_user, monkeypatch):
    from app.domains.notifications import dispatch
    from app.domains.settings.models import UserSettings

    notification = await _seed_pending(db, sample_user, channels=False, kind="next_day_plan")
    db.add(UserSettings(user_id=sample_user.id, telegram_chat_id="123"))
    await db.flush()
    sent = AsyncMock()
    monkeypatch.setattr(
        "app.domains.telegram.outbound.get_telegram_client",
        lambda: type("Client", (), {"send_message": sent})(),
    )

    await dispatch.dispatch_due(db)

    await db.refresh(notification)
    assert notification.status == "sent"
    sent.assert_awaited_once_with(chat_id="123", text="t\n\nb")


@pytest.mark.asyncio
async def test_dispatch_drops_stale_web_subscription_on_410(db, sample_user):
    from app.domains.notifications import dispatch
    from app.domains.notifications.channels.web_push import SubscriptionExpired
    from app.domains.notifications.models import NotificationChannel

    await _seed_pending(db, sample_user)
    with patch.object(dispatch.web_push, "send", AsyncMock(side_effect=SubscriptionExpired())):
        await dispatch.dispatch_due(db)

    leftover = (
        (
            await db.execute(
                select(NotificationChannel).where(NotificationChannel.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert leftover == []


@pytest.mark.asyncio
async def test_dispatch_skips_not_yet_due(db, sample_user):
    from app.domains.notifications import dispatch

    await _seed_pending(db, sample_user, send_at=datetime.now(UTC) + timedelta(hours=1))
    with patch.object(dispatch.web_push, "send", AsyncMock()) as mocked:
        await dispatch.dispatch_due(db)
    assert not mocked.called


def test_dispatch_job_registered_minute_tick():
    from apscheduler.triggers.cron import CronTrigger

    from app.core.scheduler import register_jobs, scheduler

    register_jobs()
    job = scheduler.get_job("notifications_dispatch")

    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


@pytest.mark.asyncio
async def test_dispatch_job_swallows_errors(monkeypatch):
    from app.core.scheduler import _dispatch_notifications_job
    from app.domains.notifications import dispatch

    async def _boom(db):
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatch, "dispatch_due", _boom)
    await _dispatch_notifications_job()
