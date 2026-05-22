"""SQLAlchemy models for the Google Calendar OAuth domain (Phase 8).

Two tables, one row per user invariant on gcal_connections via UniqueConstraint.
Refresh tokens persist Fernet-encrypted (see ``crypto.py``); access tokens are
NEVER persisted (D-11) — minted on demand by ``Credentials.refresh()``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class GCalConnection(Base):
    __tablename__ = "gcal_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    refresh_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    connected_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_pinged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", name="uq_gcal_connections_user_id"),
        Index("idx_gcal_connections_user_id", "user_id"),
    )


class GCalCalendar(Base):
    __tablename__ = "gcal_calendars"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    google_calendar_id: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    access_role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    background_color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    selected: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "google_calendar_id", name="uq_gcal_cal_user_calid"),
        Index("idx_gcal_calendars_user_id", "user_id"),
    )
