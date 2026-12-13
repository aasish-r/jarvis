"""Dispatch due notifications to all enrolled channels."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.notifications.channels import fcm, web_push
from app.domains.notifications.channels.web_push import SubscriptionExpired
from app.domains.notifications.models import Notification, NotificationChannel
from app.domains.notifications.service import FOCUS_WINDOW_KIND

logger = logging.getLogger(__name__)

#: A reminder older than this when the dispatcher finally sees it is dropped, not sent.
STALE_GRACE = timedelta(minutes=15)


async def _send_one(
    channel: NotificationChannel,
    *,
    title: str,
    body: str,
    deep_link: str,
    kind: str,
    ref_id: str | None,
) -> bool:
    if channel.kind == "web_push":
        await web_push.send(
            channel.token,
            title=title,
            body=body,
            deep_link=deep_link,
            kind=kind,
            ref_id=ref_id,
        )
        return True
    if channel.kind == "fcm":
        await fcm.send(
            channel.token,
            title=title,
            body=body,
            deep_link=deep_link,
            kind=kind,
            ref_id=ref_id,
        )
        return True
    logger.warning("Unknown notification channel kind %s", channel.kind)
    return False


def _naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


async def dispatch_due(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    rows = (
        (
            await db.execute(
                select(Notification).where(
                    Notification.status == "pending",
                    Notification.send_at <= now,
                )
            )
        )
        .scalars()
        .all()
    )

    for notification in rows:
        if _naive_utc(notification.send_at) < _naive_utc(now) - STALE_GRACE:
            notification.status = "cancelled"
            await db.flush()
            continue
        try:
            channels = (
                (
                    await db.execute(
                        select(NotificationChannel).where(
                            NotificationChannel.user_id == notification.user_id
                        )
                    )
                )
                .scalars()
                .all()
            )
            if notification.kind == FOCUS_WINDOW_KIND:
                # Silent sync: a browser would show it, so only phones get it.
                channels = [c for c in channels if c.kind == "fcm"]
                if not channels:
                    # Nothing to wake; not a delivery failure.
                    notification.status = "cancelled"
                    await db.flush()
                    continue
            results = await asyncio.gather(
                *[
                    _send_one(
                        channel,
                        title=notification.payload["title"],
                        body=notification.payload["body"],
                        deep_link=notification.deep_link or "/",
                        kind=notification.kind,
                        ref_id=notification.ref_id,
                    )
                    for channel in channels
                ],
                return_exceptions=True,
            )
            stale_ids = [
                channel.id
                for channel, result in zip(channels, results, strict=False)
                if isinstance(result, SubscriptionExpired)
            ]
            if stale_ids:
                await db.execute(
                    delete(NotificationChannel).where(NotificationChannel.id.in_(stale_ids))
                )

            notification.status = "sent" if any(result is True for result in results) else "failed"
            notification.sent_at = now
            await db.flush()
        except Exception:
            logger.exception("Notification dispatch failed id=%s", notification.id)
