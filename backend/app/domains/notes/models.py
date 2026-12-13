from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class NoteList(OwnedBase, TimestampMixin):
    __tablename__ = "note_lists"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Note(OwnedBase, TimestampMixin):
    __tablename__ = "notes"

    list_id: Mapped[str] = mapped_column(ForeignKey("note_lists.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_favourite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Soft delete (#576): hidden, not removed, so Undo restores the note with its comments.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Populated dynamically by service.py for response serialization. Not a column.
    comment_count: int = 0  # type: ignore[assignment]


class NoteListTask(OwnedBase):
    __tablename__ = "note_list_tasks"
    __table_args__ = (UniqueConstraint("list_id", "task_id"),)

    list_id: Mapped[str] = mapped_column(ForeignKey("note_lists.id"), nullable=False)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), nullable=False)
