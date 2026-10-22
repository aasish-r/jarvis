"""Persistence for the coaching domain.

``CoachingSignalState`` is the repetition record for signals: one row per
``(user, kind, ref_type, ref_id)``, holding when the signal was last raised, how
many times, the last outcome, and any suppression. The opener/delivery path
writes it deterministically; the model never decides whether a signal was
raised.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Index,
    Integer,
    String,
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
