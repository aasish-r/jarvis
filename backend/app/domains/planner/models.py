from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base

if TYPE_CHECKING:
    from app.domains.tasks.models import Task

LifeArea = Literal["work", "personal"]
SessionStatus = Literal["planned", "in_progress", "done", "missed", "cancelled"]
MissedReason = Literal[
    "tired",
    "interrupted",
    "avoiding",
    "unclear_what_to_do",
    "chose_something_else",
]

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


class TimeBlock(Base):
    __tablename__ = "time_blocks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'in_progress', 'done', 'missed', 'cancelled')",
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
    missed_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    learning_id: Mapped[str | None] = mapped_column(ForeignKey("learnings.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    time_block: Mapped[TimeBlock] = relationship(back_populates="feedback")
