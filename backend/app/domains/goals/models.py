from datetime import date, datetime
from typing import Literal

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

LifeArea = Literal["work", "personal"]
#: What a goal's progress is read from (#555). ``None`` means progress is set by hand.
GoalMeasure = Literal["weight", "sleep", "steps", "workouts", "kcal"]
GOAL_MEASURES: tuple[str, ...] = ("weight", "sleep", "steps", "workouts", "kcal")


class Goal(OwnedBase, TimestampMixin):
    __tablename__ = "goals"

    parent_goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    why: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    current_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The measure this goal tracks (#555); when set, progress comes from data.
    measure: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Soft delete (#576): a deleted goal is only hidden, so Undo restores it with its
    # progress notes and linked tasks. No purge job.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class GoalProgress(OwnedBase):
    __tablename__ = "goal_progress"

    goal_id: Mapped[str] = mapped_column(ForeignKey("goals.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="confirmed")
    date: Mapped[date] = mapped_column(Date, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
