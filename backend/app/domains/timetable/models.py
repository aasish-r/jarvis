"""Persistence for the user's timetable: recurring windows and dated exceptions.

A ``RoutineWindow`` is structure, not a plan: it says "deep work 10–12 on
weekdays" once, and every read derives the concrete intervals for a local day.
It is deliberately not a ``SlotSeries`` — that model materializes planner
blocks, while a routine window only ever subtracts time when computing free
blocks and is never turned into a plan occurrence (#195).

A ``TimetableException`` is the other half of a timetable: a dated statement
that the declared structure does **not** apply (holiday, travel, sick, other).
The structure is the user's decision about an ordinary week, so a holiday is a
decision about one range of days, not a rewrite of the weekly windows (#196).

Rows carry no instants: recurrence is stored as local wall clock (``start_time``
+ ``weekdays``) and converted per local day at read time, so DST and travel are
handled by the clock seam rather than by stored offsets.
"""

from __future__ import annotations

from datetime import date, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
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


class TimetableException(OwnedBase, TimestampMixin):
    """A dated range where the declared weekly structure does not apply.

    The four kinds are deliberately typed rather than free text: the coach may
    later reason about travel or illness, and a closed set keeps "holiday" from
    being spelled four ways. ``note`` is the user's own words and is optional.
    Both dates are inclusive local dates, so a one-day exception has
    ``starts_on == ends_on``. Overlap with another exception of the same user is
    rejected in the service (a range is either exceptional or it is not).
    """

    __tablename__ = "timetable_exceptions"

    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('holiday', 'travel', 'sick', 'other')",
            name="ck_timetable_exceptions_kind",
        ),
        CheckConstraint("ends_on >= starts_on", name="ck_timetable_exceptions_range"),
        Index(
            "ix_timetable_exceptions_user_dates",
            "user_id",
            "starts_on",
            "ends_on",
        ),
    )
