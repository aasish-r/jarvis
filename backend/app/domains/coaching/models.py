"""Persistence for the coaching domain.

``CoachingSignalState`` is the repetition record for signals that do not hang off
a commitment (design record §12 B2): one row per ``(user, kind, ref_type,
ref_id)``, holding when the signal was last raised, how many times, the last
outcome, and any suppression. The opener/delivery path writes it
deterministically; the model never decides whether a signal was raised.

``Commitment`` is the one promise object (design record §5.7): what the user
promised, where it came from, the typed thing it hangs off, its due and
check-back local dates, its status and reason, and the same signal-state columns
so a due promise is raised through the same machinery.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class CoachingSignalState(OwnedBase):
    """One row per signal condition: its raise/outcome history and suppression.

    ``ref_type`` and ``ref_id`` are non-null with an empty-string sentinel so the
    unique constraint behaves identically on SQLite and Postgres (NULLs would be
    distinct in both). An empty pair means a ref-less signal such as a pattern;
    distinct ``kind`` values still keep their cooldowns apart.
    """

    __tablename__ = "coaching_signal_state"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "kind",
            "ref_type",
            "ref_id",
            name="uq_coaching_signal_state_user_signal",
        ),
        Index("ix_coaching_signal_state_user", "user_id"),
    )

    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    ref_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    last_raised_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raised_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    suppressed_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Commitment(OwnedBase):
    """One promise, captured wherever a plan was made.

    ``due_at`` is when the promise should be true and ``check_back_at`` when the
    coach may raise it — separate dates, both user-local (design record §5.7).
    The four trailing columns are the signal-state record from §12 B2.
    """

    __tablename__ = "coaching_commitments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'kept', 'moved', 'dropped')",
            name="ck_coaching_commitments_status",
        ),
        CheckConstraint(
            "origin IN ('conversation', 'journal', 'slot', 'task')",
            name="ck_coaching_commitments_origin",
        ),
        Index(
            "ix_coaching_commitments_user_status_check",
            "user_id",
            "status",
            "check_back_at",
        ),
        Index("ix_coaching_commitments_user_origin", "user_id", "origin"),
        Index("ix_coaching_commitments_ref", "ref_type", "ref_id"),
        Index("ix_coaching_commitments_source_message", "source_message_id"),
    )

    what: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(20), nullable=False, default="conversation")
    ref_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    due_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    check_back_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(
        ForeignKey("coaching_commitments.id"), nullable=True
    )
    confidence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    last_raised_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raised_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    suppressed_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
