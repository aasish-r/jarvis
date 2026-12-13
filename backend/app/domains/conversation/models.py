import uuid
from datetime import UTC, date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base

# Conversation statuses. ``active`` is the user's one Conversation (the
# ``uq_conversations_active_user`` partial index allows one per user);
# ``archived`` is a reset Conversation. ``journal`` is a hidden journal thread
# (ADR-0059): never active, never listed, never shown.
CONVERSATION_STATUS_ACTIVE = "active"
CONVERSATION_STATUS_ARCHIVED = "archived"
CONVERSATION_STATUS_JOURNAL = "journal"


class Conversation(Base):
    """A thread of turns: the user's Conversation, or a hidden journal thread.

    A **journal thread** (#549, ADR-0059) holds the journal reader's silent
    Assistant turns for one entry: ``status`` is ``journal`` and ``journal_day``
    is the entry's user-local date. Because its status is never ``active``,
    ``get_or_create_active`` can never return it and the active-Conversation
    index is untouched; ``uq_conversations_journal_day`` keeps one per user per
    day. The reader creates and reads it; nothing else should. Its messages and
    the AssistantActions/PendingActions that carry its ``conversation_id`` are
    the audit trail of what Jarvis did with the entry. ``journal_day`` is NULL
    on every ordinary Conversation.
    """

    __tablename__ = "conversations"
    __table_args__ = (
        Index(
            "uq_conversations_active_user",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
        Index(
            "uq_conversations_journal_day",
            "user_id",
            "journal_day",
            unique=True,
            sqlite_where=text("journal_day IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    journal_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


#: A message role for something the owner did in the app outside a turn
#: (approved or cancelled a card, tapped Undo, tapped a card action), #577. It is
#: written just before the line that reports the result, never shown in the
#: thread, and replayed to the model as a short user-role event so a later turn
#: reads the result as the owner's act, not as a change it made unasked.
ROLE_OWNER_ACT = "owner_act"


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
    # The Capabilities an assistant reply's turn called, by name in call order
    # (#564), e.g. ``["finance.summary"]``. Names only: never arguments or
    # results, so nothing private is stored a second time. A later turn replays
    # them as a short note so the model knows the reply came from those reads.
    # NULL when the turn called nothing, and on every message from before #564.
    capability_calls: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Explicit Python default (microsecond resolution) rather than server_default: message
    # ordering is part of the contract, and SQLite's CURRENT_TIMESTAMP only resolves to the
    # second, which would let a user turn and its reply tie.
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
