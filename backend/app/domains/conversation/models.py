import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index(
            "uq_conversations_active_user",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # View References surfaced by Capabilities during this turn, so the transcript
    # survives a reload. Stored as opaque JSON: the registry owns the shape.
    view_references: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    # Attachments the user sent with this turn (#147): opaque JSON rows
    # (``{"media_type": ..., "data": <base64>}``) persisted so the transcript
    # renders them on reload. Empty for every assistant message and every
    # text-only user turn.
    attachments: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    # Explicit Python default (microsecond resolution) rather than server_default: message
    # ordering is part of the contract, and SQLite's CURRENT_TIMESTAMP only resolves to the
    # second, which would let a user turn and its reply tie.
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
