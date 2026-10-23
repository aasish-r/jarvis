from datetime import date, datetime, time
from typing import Literal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    event,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.models import OwnedBase, TimestampMixin

LifeArea = Literal["work", "personal"]


class Task(OwnedBase, TimestampMixin):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("user_id", "reference_number"),)

    reference_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ai_reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effort_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deferred_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sort_rank: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", index=True)

    # Board-only state (whiteboard, #219). ``board_rank`` is the per-user manual
    # order interpreted at render (NULL = never placed, sorts after ranked
    # cards); ``note_color`` is the optional four-swatch tint (NULL = automatic);
    # ``added_by`` is provenance for the Assistant marker (NULL = unknown).
    board_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note_color: Mapped[str | None] = mapped_column(String(20), nullable=True)
    added_by: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Populated dynamically by service.py for response serialization. Not a column.
    comment_count: int = 0  # type: ignore[assignment]


@event.listens_for(Session, "before_flush")
def assign_task_reference_numbers(session: Session, _flush_context, _instances) -> None:
    new_tasks = [
        task for task in session.new if isinstance(task, Task) and task.reference_number is None
    ]
    for user_id in {task.user_id for task in new_tasks}:
        next_reference = session.execute(
            select(func.max(Task.reference_number)).where(Task.user_id == user_id)
        ).scalar_one_or_none()
        for task in (task for task in new_tasks if task.user_id == user_id):
            next_reference = 1000 if next_reference is None else next_reference + 1
            task.reference_number = next_reference
