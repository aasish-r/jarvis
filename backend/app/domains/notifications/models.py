from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase

CHANNEL_KINDS = ("web_push", "fcm")
NOTIFICATION_STATUSES = ("pending", "sent", "failed", "cancelled")


class NotificationChannel(OwnedBase):
    __tablename__ = "notification_channels"
    __table_args__ = (
        UniqueConstraint("user_id", "token", name="uq_notification_channels_user_token"),
        Index("ix_notification_channels_user", "user_id"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    token: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Notification(OwnedBase):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_status_send_at", "status", "send_at"),
        Index("ix_notifications_ref_id", "ref_id"),
        UniqueConstraint("user_id", "kind", "ref_id", name="uq_notifications_user_kind_ref"),
    )

    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    deep_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    send_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
