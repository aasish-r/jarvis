"""Persistence for dispositions (#182): one shared resolution record.

A disposition is *why* a day item ended the way it did, and the design record
(§5.2, §12 I5) is explicit that the same work item can be dropped twice for two
different reasons. That rules out a ``disposition`` column on ``TimeBlock`` and
``Task``: the reason is a fact about one resolution, not a property of the item.
So one row references the resolved thing by ``(ref_type, ref_id)`` and the item
itself is never altered by this table.

#207 makes the row **day-scoped**: ``resolution_day`` is the user-local day the
outcome belongs to, so a block moved to another day is unresolved again there
(the same row no longer matches the destination day). ``destination`` stores the
structured place a ``moved`` item went, so a surface can say where it went
without reading the planner back and guessing.

The row is deliberately outside ``coaching/models.py``: that module ships the
wave-1 signal-state schema and is not part of the day-loop change. It is
imported from ``coaching/dispositions.py`` so ``Base.metadata`` sees the table
whenever the day loop is imported.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class CoachingDisposition(OwnedBase):
    """One resolved day item: what happened, when it belonged to, and why.

    ``status`` is the three-state outcome the day loop negotiates
    (``done | moved | dropped``). ``reason`` is one of the eight-value picker in
    ``coaching/reasons.py``: optional for every outcome — a one-tap ``done``, a
    ``moved`` with a destination, and a ``dropped`` gesture all stand without one
    (#207/#223).

    One row per ``(user, ref_type, ref_id)`` keeps the loop idempotent: re-asking
    the same item updates the record instead of stacking a second one, and the
    day-loop read can join the day's items to their dispositions without a
    "latest row" subquery.

    ``resolution_day`` is the user-local day the outcome belongs to. A moved item
    keeps the *source* day here, so on its destination day it is an ordinary
    unresolved plan item again. ``destination`` is the structured record of where
    it went: a block's local wall-clock ``starts_at``/``ends_at`` and recurrence
    ``scope``, or a task's ``scheduled_date``/``scheduled_time``/``backlog``.
    """

    __tablename__ = "coaching_dispositions"
    __table_args__ = (
        CheckConstraint(
            "ref_type IN ('time_block', 'task')",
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
        Index("ix_coaching_dispositions_user_resolution_day", "user_id", "resolution_day"),
    )

    ref_type: Mapped[str] = mapped_column(String(20), nullable=False)
    ref_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    resolution_day: Mapped[date] = mapped_column(Date, nullable=False)
    destination: Mapped[dict | None] = mapped_column(JSON, nullable=True)


__all__ = ["CoachingDisposition"]
