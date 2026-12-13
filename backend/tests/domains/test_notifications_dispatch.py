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


@pytest.mark.asyncio
async def test_dispatch_cancels_reminder_more_than_15_minutes_overdue(db, sample_user):
    from app.domains.notifications import dispatch

    stale = await _seed_pending(db, sample_user, send_at=datetime.now(UTC) - timedelta(minutes=20))
    send = AsyncMock()
    with patch.object(dispatch.web_push, "send", send):
        await dispatch.dispatch_due(db)
    await db.refresh(stale)
    assert stale.status == "cancelled"
    assert stale.sent_at is None
    send.assert_not_called()


@pytest.mark.asyncio
async def test_dispatch_sends_reminder_5_minutes_overdue(db, sample_user):
    from app.domains.notifications import dispatch

    late = await _seed_pending(db, sample_user, send_at=datetime.now(UTC) - timedelta(minutes=5))
    send = AsyncMock()
    with patch.object(dispatch.web_push, "send", send):
        await dispatch.dispatch_due(db)
    await db.refresh(late)
    assert late.status == "sent"
    send.assert_called_once()


@pytest.mark.asyncio
async def test_rescheduling_a_dismissed_notification_clears_dismissed_at(db, sample_user):
    from app.domains.notifications.service import dismiss, schedule

    kwargs = dict(
        kind="next_day_plan", title="t", body="b", deep_link="/planner", ref_id="2026-01-01"
    )
    first = await schedule(db, sample_user.id, send_at=datetime.now(UTC), **kwargs)
    assert await dismiss(db, sample_user.id, first.id) is not None
    assert first.dismissed_at is not None

    again = await schedule(db, sample_user.id, send_at=datetime.now(UTC), **kwargs)
    assert again.id == first.id
    assert again.dismissed_at is None
