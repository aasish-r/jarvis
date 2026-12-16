from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base

if TYPE_CHECKING:
    from app.domains.tasks.models import Task

LifeArea = Literal["work", "personal"]
# The statuses a live block can have; every read and every payload speaks these.
SessionStatus = Literal["planned", "in_progress", "done", "cancelled"]
#: A deleted block (ADR-0064): the row stays as a tombstone so Undo can bring it
#: back and a deleted series occurrence is never re-materialized. Reads that list
#: statuses explicitly never see it; ``status_before_delete`` keeps what Undo
#: restores.
DELETED_STATUS = "deleted"

# M:N junction table — no payload columns (D-08).
time_block_tasks = Table(
    "time_block_tasks",
    Base.metadata,
    Column(
        "time_block_id",
        String(36),
        ForeignKey("time_blocks.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "task_id",
        String(36),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("ix_time_block_tasks_task_id", "task_id"),
)


class SlotSeries(Base):
    __tablename__ = "slot_series"
    __table_args__ = (Index("ix_slot_series_user_start", "user_id", "start_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    block_type: Mapped[str] = mapped_column(String(50), nullable=False)
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    goal_id: Mapped[str | None] = mapped_column(
        ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="manual", server_default="manual"
    )
    freq: Mapped[str] = mapped_column(String(20), nullable=False)
    interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    dow_mask: Mapped[str | None] = mapped_column(String(7), nullable=True)
    month_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    materialized_through: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TimeBlock(Base):
    __tablename__ = "time_blocks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'in_progress', 'done', 'cancelled', 'deleted')",
            name="ck_time_blocks_status",
        ),
        Index("ix_time_blocks_user_starts", "user_id", "starts_at"),
        Index(
            "uq_time_blocks_user_in_progress",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'in_progress'"),
            postgresql_where=text("status = 'in_progress'"),
        ),
        Index(
            "uq_time_blocks_series_start",
            "series_id",
            "starts_at",
            unique=True,
            sqlite_where=text("series_id IS NOT NULL"),
            postgresql_where=text("series_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    block_type: Mapped[str] = mapped_column(String(50), nullable=False)
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="planned")
    # Set only while ``status`` is ``deleted``: the status Undo puts back.
    status_before_delete: Mapped[str | None] = mapped_column(String(50), nullable=True)
    snooze_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    goal_id: Mapped[str | None] = mapped_column(
        ForeignKey("goals.id", ondelete="SET NULL"), nullable=True, index=True
    )
    goal: Mapped[Goal | None] = relationship("Goal", lazy="selectin")  # noqa: F821
    series_id: Mapped[str | None] = mapped_column(
        ForeignKey("slot_series.id", ondelete="SET NULL"), nullable=True, index=True
    )
    series: Mapped[SlotSeries | None] = relationship("SlotSeries", lazy="selectin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    tasks: Mapped[list[Task]] = relationship("Task", secondary=time_block_tasks, lazy="selectin")
    feedback: Mapped[SessionFeedback | None] = relationship(
        back_populates="time_block",
        uselist=False,
        lazy="selectin",
        cascade="all, delete-orphan",
    )

    @property
    def recurrence(self) -> dict | None:
        """The rule echoed on a materialized occurrence, or None for one-offs.

        Reads the already-loaded ``series`` relationship out of ``__dict__`` so a
        partially-hydrated block never triggers an implicit async lazy load.
        """
        series = self.__dict__.get("series")
        if series is None:
            return None
        from app.domains.planner.recurrence import weekdays_from_mask

        weekdays = weekdays_from_mask(series.dow_mask)
        return {
            "freq": series.freq,
            "interval": series.interval,
            "weekdays": weekdays,
            "month_day": series.month_day,
            "until": series.end_date,
            "count": series.count,
            "start_date": series.start_date,
            "end_date": series.end_date,
        }


class SessionFeedback(Base):
    __tablename__ = "session_feedback"
    __table_args__ = (Index("ix_session_feedback_user", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    time_block_id: Mapped[str] = mapped_column(
        ForeignKey("time_blocks.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    focus_rating: Mapped[int | None] = mapped_column(nullable=True)
    work_rating: Mapped[int | None] = mapped_column(nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    time_block: Mapped[TimeBlock] = relationship(back_populates="feedback")
