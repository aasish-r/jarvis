"""Dispatch due notifications to all enrolled channels."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.notifications.channels import fcm, web_push
from app.domains.notifications.channels.web_push import SubscriptionExpired
from app.domains.notifications.models import Notification, NotificationChannel

logger = logging.getLogger(__name__)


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
            from app.domains.telegram.outbound import notify_notification

            telegram_sent = False
            if notification.kind in {"weekly_reflection_ready", "next_day_plan"}:
                telegram_sent = await notify_notification(
                    db,
                    notification.user_id,
                    notification.payload["title"],
                    notification.payload["body"],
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

            notification.status = (
                "sent" if telegram_sent or any(result is True for result in results) else "failed"
            )
            notification.sent_at = now
            await db.flush()
        except Exception:
            logger.exception("Notification dispatch failed id=%s", notification.id)
