import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class PendingAction(Base):
    """A destructive Capability staged for the user's explicit confirmation.

    Generalizes the Telegram pending-action pattern (``pending_telegram_actions``)
    for the Conversation: any destructive Capability can be staged by name with
    its typed params, then executed only on approval.

    The row outlives its answer: approve/reject set ``resolution`` instead of
    deleting it, so a caller that staged it (a journal note, #549) can read how
    it ended. ``None`` is open (or expired, once ``expires_at`` passes).
    """

    __tablename__ = "pending_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id"), nullable=True, index=True
    )
    capability_name: Mapped[str] = mapped_column(String(100), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    items: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    """The affected records (``[{"id", "label"}]``) the confirmation card lists.

    Additive and defaulted to ``[]`` so a preview that names no items still
    stages and renders as before.
    """
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    resolution: Mapped[str | None] = mapped_column(String(16), nullable=True)
    """``approved`` | ``rejected`` once answered; ``None`` while open or expired."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )


class AssistantAction(Base):
    """A reversible write the Assistant applied, with how to undo it."""

    __tablename__ = "assistant_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id"), nullable=True, index=True
    )
    message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id"), nullable=True, index=True
    )
    capability_name: Mapped[str] = mapped_column(String(100), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    undo_capability_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    undo_params: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="applied")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
