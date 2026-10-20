from datetime import date, datetime, time

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class SleepLog(OwnedBase, TimestampMixin):
    __tablename__ = "sleep_logs"

    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    bed_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    wake_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nap_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")


# --- Device sleep evidence (#194) -------------------------------------------
#
# #175 uploads a retained snapshot of *derived* sleep evidence through the
# existing Health Connect device data plane. These three tables store that
# snapshot so the server can infer sleep/wake without re-reading the phone.
# Only summaries and merged windows are retained — the payload never contains a
# per-event transition stream, and none would be stored if it did.
#
# Instants are naive UTC (the same convention as every other imported Health
# Connect record); the read seam converts to the user's local clock.


class SleepEvidenceSession(OwnedBase):
    """A Health Connect sleep-session summary from a paired device.

    ``source_id`` is the Health Connect metadata id, scoped to the user so two
    users can never share a row. ``stage_minutes`` holds canonical stage keys
    only (awake/sleeping/light/deep/rem/out_of_bed/unknown); raw stage records
    stay on the device.
    """

    __tablename__ = "sleep_evidence_sessions"

    source_id: Mapped[str] = mapped_column(String(255), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    source_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stage_minutes: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "source_id", name="uq_sleep_evidence_sessions_user_source"),
        Index("ix_sleep_evidence_sessions_user_ended", "user_id", "ended_at"),
    )


class SleepActivityWindow(OwnedBase):
    """A merged device activity/inactivity span (derived on device, not raw events).

    Only ``inactive`` spans feed the phone-activity fallback; ``active`` spans
    are kept so an interrupted night can be judged (and for audit). The unique
    identity is the span itself — the device uploads the retained snapshot each
    sync and the receiver replaces it.
    """

    __tablename__ = "sleep_activity_windows"

    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "started_at",
            "ended_at",
            "kind",
            name="uq_sleep_activity_windows_identity",
        ),
        Index("ix_sleep_activity_windows_user_started", "user_id", "started_at"),
    )


class SleepDeviceWindow(OwnedBase):
    """A nightly sleep/wake window derived on the device, with source/confidence.

    The server re-derives its canonical window from the session/activity
    evidence and uses these rows as a fallback (e.g. summaries pruned on device)
    and as an audit trail. Source and confidence are mandatory by construction.
    """

    __tablename__ = "sleep_device_windows"

    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "started_at",
            "ended_at",
            "source",
            name="uq_sleep_device_windows_identity",
        ),
        Index("ix_sleep_device_windows_user_started", "user_id", "started_at"),
    )
