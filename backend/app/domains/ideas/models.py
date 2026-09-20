from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class IdeaList(OwnedBase, TimestampMixin):
    __tablename__ = "idea_lists"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Idea(OwnedBase, TimestampMixin):
    __tablename__ = "ideas"

    list_id: Mapped[str] = mapped_column(ForeignKey("idea_lists.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_favourite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class IdeaListTask(OwnedBase):
    __tablename__ = "idea_list_tasks"
    __table_args__ = (UniqueConstraint("list_id", "task_id"),)

    list_id: Mapped[str] = mapped_column(ForeignKey("idea_lists.id"), nullable=False)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), nullable=False)
