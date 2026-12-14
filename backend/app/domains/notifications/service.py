"""Notification service primitives used by notification-producing features."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.notifications.models import Notification, NotificationChannel
from app.domains.settings.push import Initiation
from app.domains.settings.service import may_initiate

logger = logging.getLogger(__name__)

#: The kinds the bell inbox shows (list, read and dismiss all use this one set).
INBOX_KINDS = ("weekly_reflection_ready", "next_day_plan")

#: Silent, FCM-only sync message; the Android app wakes its pause watcher on it.
FOCUS_WINDOW_KIND = "focus_window"


def _payload(title: str, body: str) -> dict[str, str]:
    title_value = title.strip()
    body_value = body.strip()
    if not title_value:
        raise ValueError("title must be non-empty")
    if not body_value:
        raise ValueError("body must be non-empty")
    return {"title": title_value, "body": body_value}


async def schedule(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    title: str,
    body: str,
    deep_link: str,
    send_at: datetime,
    ref_id: str | None = None,
) -> Notification:
    if ref_id is not None:
        notification = await db.scalar(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.kind == kind,
                Notification.ref_id == ref_id,
            )
        )
        if notification is not None:
            notification.payload = _payload(title, body)
            notification.deep_link = deep_link
            notification.send_at = send_at
            notification.status = "pending"
            notification.sent_at = None
            notification.read_at = None
            notification.dismissed_at = None
            await db.flush()
            return notification

    notification = Notification(
        user_id=user_id,
        kind=kind,
        payload=_payload(title, body),
        deep_link=deep_link,
        send_at=send_at,
        ref_id=ref_id,
    )
    db.add(notification)
    await db.flush()
    return notification


async def cancel_by_ref(db: AsyncSession, user_id: str, kind: str, ref_id: str) -> int:
    result = await db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.kind == kind,
            Notification.ref_id == ref_id,
            Notification.status == "pending",
        )
        .values(status="cancelled")
    )
    return result.rowcount or 0


async def send_now(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    title: str,
    body: str,
    deep_link: str,
) -> Notification:
    return await schedule(
        db,
        user_id,
        kind=kind,
        title=title,
        body=body,
        deep_link=deep_link,
        send_at=datetime.now(UTC),
    )


async def send_focus_window(db: AsyncSession, user_id: str, ref_id: str) -> Notification:
    """Silent sync: tell the owner's phones a focus window started or ended.

    A data-only, high-priority FCM message (never Web Push, see ``dispatch_due``)
    that wakes the Android pause watcher so it refreshes its focus context. It
    shows nothing, so it is not contact: no push-level or reminder gate, and not
    an inbox kind. ``ref_id`` is the focus block; replaying it for the same block
    resets the row to pending, so a start and then a finish each send once.
    """
    return await schedule(
        db,
        user_id,
        kind=FOCUS_WINDOW_KIND,
        title="Focus window",
        body="Focus window changed",
        deep_link="/planner",
        send_at=datetime.now(UTC),
        ref_id=ref_id,
    )


async def create_weekly_ready(
    db: AsyncSession, user_id: str, week_start: date, summary_id: str
) -> Notification | None:
    """Create the weekly "reflection is ready" bell item, if push level allows it.

    Returns None when the user's global push level suppresses this class of
    unprompted contact (#170). The reflection itself is still generated and
    readable on the Journal surface.
    """
    if not await may_initiate(db, user_id, Initiation.REFLECTION):
        logger.info("Weekly reflection bell item suppressed by push level user=%s", user_id)
        return None

    existing = await db.scalar(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.kind == "weekly_reflection_ready",
            Notification.ref_id == summary_id,
        )
    )
    if existing is not None:
        # Already created for this summary: keep its read/dismissed state.
        return existing

    return await schedule(
        db,
        user_id,
        kind="weekly_reflection_ready",
        title="Weekly reflection",
        body="Your weekly reflection is ready.",
        deep_link=f"/journal?date={week_start + timedelta(days=6)}",
        send_at=datetime.now(UTC),
        ref_id=summary_id,
    )


async def create_next_day_plan_ready(
    db: AsyncSession, user_id: str, target_date: date
) -> Notification | None:
    """Create the evening "Plan tomorrow" bell item, if push level allows it.

    Returns None when the user's global push level suppresses this class of
    unprompted contact (#170).
    """
    if not await may_initiate(db, user_id, Initiation.DAY_AHEAD):
        logger.info("Next-day plan bell item suppressed by push level user=%s", user_id)
        return None

    notification = await schedule(
        db,
        user_id,
        kind="next_day_plan",
        title="Plan tomorrow",
        body="Your tasks and plans are ready when you are.",
        deep_link=(
            f"/planner?date={target_date.isoformat()}&from=journal"
            f"&journal_date={(target_date - timedelta(days=1)).isoformat()}"
        ),
        send_at=datetime.now(UTC),
        ref_id=target_date.isoformat(),
    )
    # Retire earlier reminders the user never opened so the bell only keeps ones
    # they engaged with. Opened (read_at set) items are preserved; dismissed ones
    # are already out of the inbox and are cleaned up here too.
    await db.execute(
        delete(Notification).where(
            Notification.user_id == user_id,
            Notification.kind == "next_day_plan",
            Notification.id != notification.id,
            Notification.read_at.is_(None),
        )
    )
    await db.flush()
    return notification


async def list_inbox(db: AsyncSession, user_id: str) -> list[Notification]:
    rows = await db.execute(
        select(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.kind.in_(INBOX_KINDS),
            Notification.dismissed_at.is_(None),
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
    )
    return list(rows.scalars().all())


async def mark_read(db: AsyncSession, user_id: str, notification_id: str) -> Notification | None:
    notification = await db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
            Notification.kind.in_(INBOX_KINDS),
        )
    )
    if notification is None:
        return None
    notification.read_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.notifications)
    return notification


async def dismiss(db: AsyncSession, user_id: str, notification_id: str) -> Notification | None:
    """Dismiss an inbox item; idempotent, so a stale second view can still clear it.

    Returns None only when the item is not the user's or not an inbox kind.
    """
    notification = await db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
            Notification.kind.in_(INBOX_KINDS),
        )
    )
    if notification is None:
        return None
    if notification.dismissed_at is None:
        notification.dismissed_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.notifications)
    return notification


async def enroll_channel(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    token: str,
    platform: str | None = None,
) -> NotificationChannel:
    existing = await db.scalar(
        select(NotificationChannel).where(
            NotificationChannel.user_id == user_id, NotificationChannel.token == token
        )
    )
    if existing is not None:
        existing.kind = kind
        existing.platform = platform
        await db.flush()
        write_effect(EffectResource.notifications)
        return existing

    channel = NotificationChannel(user_id=user_id, kind=kind, token=token, platform=platform)
    db.add(channel)
    await db.flush()
    write_effect(EffectResource.notifications)
    return channel


async def list_channels(db: AsyncSession, user_id: str) -> list[NotificationChannel]:
    rows = await db.execute(
        select(NotificationChannel)
        .where(NotificationChannel.user_id == user_id)
        .order_by(NotificationChannel.created_at, NotificationChannel.id)
    )
    return list(rows.scalars().all())


async def remove_channel(db: AsyncSession, user_id: str, channel_id: str) -> bool:
    channel = await db.scalar(
        select(NotificationChannel).where(
            NotificationChannel.user_id == user_id, NotificationChannel.id == channel_id
        )
    )
    if channel is None:
        return False
    await db.delete(channel)
    await db.flush()
    write_effect(EffectResource.notifications)
    return True
