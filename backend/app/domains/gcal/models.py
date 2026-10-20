"""SQLAlchemy models for the Google Calendar OAuth domain (Phase 8).

Two connection tables (``gcal_connections``, one row per user invariant via
UniqueConstraint; ``gcal_calendars``) plus the cached busy/free rollup
(``gcal_busy_days`` header + ``gcal_busy_intervals`` rows).

Refresh tokens persist Fernet-encrypted (see ``crypto.py``); access tokens are
NEVER persisted (D-11) — minted on demand by ``Credentials.refresh()``.

The busy rollup deliberately stores **no event titles or descriptions**: only
the interval bounds and the ``(calendar_id, event_id)`` source identity, so the
cache can answer "when is this user busy" without retaining calendar content.
Rows are per user-local day (``local_date`` + the ``timezone`` that defined the
bucket) and are replaced per sync; ``synced_at`` is the cache's freshness mark.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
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
    # Busy/free cache freshness. ``cache_synced_at`` is stamped only after a
    # successful full-window sync; ``cache_sync_error`` keeps the last failure
    # so a reader can tell "never synced" from "sync is failing".
    cache_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cache_sync_error: Mapped[str | None] = mapped_column(String(255), nullable=True)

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


class GCalBusyDay(Base):
    """One cached local day of busy/free state.

    The row's existence is the cache's "this day was synced" marker: a day with
    zero events still gets a row (``busy_seconds == 0``), which is how a reader
    distinguishes a genuinely free day from a day that was never fetched. The
    ``timezone`` column records which zone defined the day bucket, so a user
    timezone change makes stale buckets readable as unknown instead of silently
    wrong.
    """

    __tablename__ = "gcal_busy_days"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    busy_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "local_date", name="uq_gcal_busy_days_user_date"),
        Index("ix_gcal_busy_days_local_date", "local_date"),
    )


class GCalBusyInterval(Base):
    """A busy interval clipped to one user-local day.

    ``starts_at``/``ends_at`` are naive UTC, matching the rest of the schema;
    they never cross the stored ``local_date`` boundary (a midnight-spanning
    event becomes one row on each day it touches). ``source_calendar_id`` +
    ``source_event_id`` is the stable source identity used for per-day
    replacement. Titles/descriptions are intentionally absent.
    """

    __tablename__ = "gcal_busy_intervals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    source_calendar_id: Mapped[str] = mapped_column(String(255), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(1024), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "local_date",
            "source_calendar_id",
            "source_event_id",
            name="uq_gcal_busy_intervals_identity",
        ),
        Index("ix_gcal_busy_intervals_user_date", "user_id", "local_date"),
        Index("ix_gcal_busy_intervals_local_date", "local_date"),
    )
