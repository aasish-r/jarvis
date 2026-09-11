import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class UserSettings(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        UniqueConstraint("telegram_chat_id", name="uq_user_settings_telegram_chat_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    push_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    enabled_widgets: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: ["yesterday", "open_loops", "body_today", "week_question"],
    )
    rail_collapsed_by_page: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    show_planner_setup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_destructive_actions: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
