"""Persistence for the daily digest (#186), kept out of ``coaching/models.py``.

A digest item is one observation the coach chose to raise at journal time
(Ruling 20, tier 2). It is deliberately a *copy* of the signal's wording, not a
live read: the daily summary is generated once and must keep showing what was
noticed that day even after the underlying data changes. ``kind`` plus the
typed ref are the signal identity, so the same condition cannot appear twice in
one day; ``carried_from`` is the only carry-over bookkeeping — an item with it
set may never be carried again.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class CoachingDigestItem(OwnedBase):
    """One answerable observation in a user-local day's digest.

    ``ref_type``/``ref_id`` use the same empty-string sentinel as
    ``CoachingSignalState`` so the unique key behaves identically on SQLite and
    Postgres (NULLs are distinct in both). ``status`` is ``pending`` until the
    user answers it, then ``answered``; an unanswered item is ``expired`` when
    the day closes. ``answer_reason`` is one of the closed eight coaching
    reasons; the done/moved/dropped disposition itself is fed to the signal
    framework, where the coach's outcome vocabulary lives.
    """

    __tablename__ = "coaching_digest_items"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "day",
            "kind",
            "ref_type",
            "ref_id",
            name="uq_coaching_digest_items_user_day_signal",
        ),
        Index(
            "ix_coaching_digest_items_user_day_status",
            "user_id",
            "day",
            "status",
        ),
    )

    day: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    ref_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    carried_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    answer_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)


__all__ = ["CoachingDigestItem"]
