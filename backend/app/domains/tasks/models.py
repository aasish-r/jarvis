import uuid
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

from app.core.models import Base

LifeArea = Literal["work", "personal"]


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("user_id", "reference_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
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
    deferred_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sort_rank: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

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
