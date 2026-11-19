"""The ``memories`` table: one durable fact per row (issue #290 / T1).

A memory is a fact the user told Jarvis in their own words — a person, a
recurring schedule, a preference — kept with its provenance so the Assistant can
recall it in a later conversation. ``schedule`` is an *optional weekly
recurrence* that describes the fact ("this comes around every Tue/Fri"), never
an action: capabilities use it only to resolve the fact's next occurrence.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

MEMORY_CATEGORIES = ("person", "schedule", "preference", "home", "money", "other")
MEMORY_SOURCES = ("user_stated", "journal_extracted", "finance_note")
MEMORY_STATUSES = ("active", "forgotten")

_CATEGORY_CHECK = "category IN ('person', 'schedule', 'preference', 'home', 'money', 'other')"
_SOURCE_CHECK = "source IN ('user_stated', 'journal_extracted', 'finance_note')"
_STATUS_CHECK = "status IN ('active', 'forgotten')"


class Memory(OwnedBase, TimestampMixin):
    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint(_CATEGORY_CHECK, name="ck_memories_category"),
        CheckConstraint(_SOURCE_CHECK, name="ck_memories_source"),
        CheckConstraint(_STATUS_CHECK, name="ck_memories_status"),
        # The digest reads the active set for one owner; forgotten rows are only
        # ever fetched by id/status, so (user, status, recency) covers both.
        Index("ix_memories_user_status_updated", "user_id", "status", "updated_at"),
        # A self-authored fact finds its record by (type, id): the Expense drawer's
        # receipt reads the active fact its Note produced.
        Index("ix_memories_user_source_ref", "user_id", "source_ref_type", "source_ref_id"),
    )

    # One fact in the user's own words, whitespace-normalized, at most 500 chars.
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="other")
    # Weekly recurrence only: {"weekdays": [1, 4], "time": "10:00",
    # "duration_minutes": 60}; Monday is 0 (task/planner convention).
    schedule: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="user_stated")
    # Provenance: the user message that taught Jarvis the fact, when known.
    source_message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), nullable=True)
    # Provenance for a fact Jarvis wrote itself: the record it was distilled from
    # (``finance_transaction`` + the Expense id for a ``finance_note``). Not an FK:
    # the type picks the table.
    source_ref_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_ref_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    forgotten_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
