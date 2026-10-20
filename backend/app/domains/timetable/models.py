"""Persistence for the user's timetable: recurring declared weekly windows.

A ``RoutineWindow`` is structure, not a plan: it says "deep work 10–12 on
weekdays" once, and every read derives the concrete intervals for a local day.
It is deliberately not a ``SlotSeries`` — that model materializes planner
blocks, while a routine window only ever subtracts time when computing free
blocks and is never turned into a plan occurrence (#195).

Rows carry no instants: recurrence is stored as local wall clock (``start_time``
+ ``weekdays``) and converted per local day at read time, so DST and travel are
handled by the clock seam rather than by stored offsets.
"""

from __future__ import annotations

from datetime import time

from sqlalchemy import CheckConstraint, Index, Integer, String, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class RoutineWindow(OwnedBase, TimestampMixin):
    """One recurring weekly window of the user's declared (or seeded) structure.

    ``source`` is ``inferred`` only for the first draft seeded from #194's sleep
    inference; the correction pass rewrites the set as ``declared``. ``weekdays``
    is the repo's Mon-first ``MTWTFSS`` mask (``-`` means off).
    """

    __tablename__ = "routine_windows"

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="declared", server_default="declared"
    )
    weekdays: Mapped[str] = mapped_column(String(7), nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('sleep', 'work', 'focus', 'life', 'play')",
            name="ck_routine_windows_kind",
        ),
        CheckConstraint(
            "source IN ('declared', 'inferred')",
            name="ck_routine_windows_source",
        ),
        CheckConstraint(
            "duration_minutes >= 1 AND duration_minutes <= 1440",
            name="ck_routine_windows_duration",
        ),
        UniqueConstraint(
            "user_id",
            "kind",
            "weekdays",
            "start_time",
            name="uq_routine_windows_user_identity",
        ),
        Index("ix_routine_windows_user_kind_source", "user_id", "kind", "source"),
    )
