"""Persistence for dispositions (#182): one shared resolution record.

A disposition is *why* a day item ended the way it did, and the design record
(§5.2, §12 I5) is explicit that the same work item can be dropped twice for two
different reasons. That rules out a ``disposition`` column on ``TimeBlock`` and
``Task``: the reason is a fact about one resolution, not a property of the item.
So one row references the resolved thing by ``(ref_type, ref_id)`` and the item
itself is never altered by this table.

The row is deliberately outside ``coaching/models.py``: that module ships the
wave-1 signal/commitment schema and is not part of the day-loop change. It is
imported from ``coaching/dispositions.py`` so ``Base.metadata`` sees the table
whenever the day loop is imported.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class CoachingDisposition(OwnedBase):
    """One resolved day item: what happened and the reason the user gave.

    ``status`` is the three-state outcome the day loop negotiates
    (``done | moved | dropped``) and ``reason`` is always present — the
    eight-reason picker from ``coaching/reasons.py`` is required for every
    status, because the reason is what selects the intervention (§5.11).

    One row per ``(user, ref_type, ref_id)`` keeps the loop idempotent: re-asking
    the same item updates the record instead of stacking a second one, and the
    day-loop read can join the day's items to their dispositions without a
    "latest row" subquery.
    """

    __tablename__ = "coaching_dispositions"
    __table_args__ = (
        CheckConstraint(
            "ref_type IN ('time_block', 'task', 'commitment')",
            name="ck_coaching_dispositions_ref_type",
        ),
        CheckConstraint(
            "status IN ('done', 'moved', 'dropped')",
            name="ck_coaching_dispositions_status",
        ),
        UniqueConstraint(
            "user_id",
            "ref_type",
            "ref_id",
            name="uq_coaching_dispositions_user_ref",
        ),
        Index("ix_coaching_dispositions_user_resolved", "user_id", "resolved_at"),
    )

    ref_type: Mapped[str] = mapped_column(String(20), nullable=False)
    ref_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


__all__ = ["CoachingDisposition"]
