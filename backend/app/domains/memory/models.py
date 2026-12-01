"""The ``memories`` table: one durable fact per row (issue #290 / T1).

A memory is a fact the user told Jarvis in their own words — a person, a
recurring schedule, a preference — kept with its provenance so the Assistant can
recall it in a later conversation. ``schedule`` is an *optional weekly
recurrence* that describes the fact ("this comes around every Tue/Fri"), never
an action: capabilities use it only to resolve the fact's next occurrence.

A **private fact** (#543, category ``private``) is one of a fixed vocabulary of
details Jarvis uses only in code to open locked statements: ``text`` is a
non-secret label ("Date of birth", "HDFC Regalia card") and the value lives only in
``value_encrypted`` (the ``app.core.secrets`` seam). ``memory/private.py`` is the
only reader and writer of the value; no read path, prompt or log ever carries it.

**Scoped memory** (#552, ADR-0060): ``domain`` decides when a memory reaches the
model (``everywhere`` every turn, at most 8; ``planning`` / ``money`` / ``health`` /
``food`` attached to that domain's tool results; ``looked_up`` only when searched).
``kind`` is the display label (fact, preference, rule, lesson, private) and
``source_quote`` keeps the owner's words the memory came from. ``category`` stays as
the private-fact discriminator and legacy grouping; new code reads ``kind``.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

MEMORY_CATEGORIES = ("person", "schedule", "preference", "home", "money", "other", "private")
MEMORY_SOURCES = ("user_stated", "journal_extracted", "finance_note")
MEMORY_STATUSES = ("active", "forgotten")
# When a memory reaches the model (ADR-0060). ``looked_up`` is the default: it is
# found only through a search, never loaded.
MEMORY_DOMAINS = ("everywhere", "planning", "money", "health", "food", "looked_up")
# The display label only; ``private`` mirrors ``category == "private"``.
MEMORY_KINDS = ("fact", "preference", "rule", "lesson", "private")


def default_domain(category: str | None) -> str:
    """The domain a row gets when its writer names none (the migration's fixed mapping).

    ``preference`` is not mapped here: it goes Everywhere only while there is room,
    which needs the database (``service.remember``).
    """
    return {"money": "money", "schedule": "planning"}.get(category or "", "looked_up")


def default_kind(category: str | None) -> str:
    """The kind a row gets when its writer names none."""
    return {"preference": "preference", "private": "private"}.get(category or "", "fact")


def _domain_default(context) -> str:
    return default_domain(context.get_current_parameters().get("category"))


def _kind_default(context) -> str:
    return default_kind(context.get_current_parameters().get("category"))


# The private-fact vocabulary (#543). Scope: ``card_last4`` -> card account id,
# ``customer_id`` -> institution name, ``statement_password`` -> account id or
# ``cas:depository`` / ``cas:rta``; the identity fields are unscoped.
PRIVATE_FIELDS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "pan",
    "mobile",
    "card_last4",
    "customer_id",
    "statement_password",
)

_CATEGORY_CHECK = (
    "category IN ('person', 'schedule', 'preference', 'home', 'money', 'other', 'private')"
)
_PRIVATE_FIELD_CHECK = (
    "private_field IS NULL OR private_field IN ("
    + ", ".join(f"'{f}'" for f in PRIVATE_FIELDS)
    + ")"
)
# A private row has a field and a value; no other row has either.
_PRIVATE_SHAPE_CHECK = (
    "(category = 'private' AND private_field IS NOT NULL AND value_encrypted IS NOT NULL)"
    " OR (category != 'private' AND private_field IS NULL AND private_scope IS NULL"
    " AND value_encrypted IS NULL)"
)
_SOURCE_CHECK = "source IN ('user_stated', 'journal_extracted', 'finance_note')"
_STATUS_CHECK = "status IN ('active', 'forgotten')"
_DOMAIN_CHECK = "domain IN (" + ", ".join(f"'{d}'" for d in MEMORY_DOMAINS) + ")"
_KIND_CHECK = "kind IN (" + ", ".join(f"'{k}'" for k in MEMORY_KINDS) + ")"


class Memory(OwnedBase, TimestampMixin):
    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint(_CATEGORY_CHECK, name="ck_memories_category"),
        CheckConstraint(_SOURCE_CHECK, name="ck_memories_source"),
        CheckConstraint(_STATUS_CHECK, name="ck_memories_status"),
        CheckConstraint(_DOMAIN_CHECK, name="ck_memories_domain"),
        CheckConstraint(_KIND_CHECK, name="ck_memories_kind"),
        CheckConstraint(_PRIVATE_FIELD_CHECK, name="ck_memories_private_field"),
        CheckConstraint(_PRIVATE_SHAPE_CHECK, name="ck_memories_private_shape"),
        # The digest reads the active set for one owner; forgotten rows are only
        # ever fetched by id/status, so (user, status, recency) covers both.
        Index("ix_memories_user_status_updated", "user_id", "status", "updated_at"),
        # A self-authored fact finds its record by (type, id): the Expense drawer's
        # receipt reads the active fact its Note produced.
        Index("ix_memories_user_source_ref", "user_id", "source_ref_type", "source_ref_id"),
        # At most one active private fact per (owner, field, scope); an unscoped
        # fact's scope reads as ''. Replacing one forgets the old row first.
        Index(
            "uq_memories_private_active",
            "user_id",
            "private_field",
            text("coalesce(private_scope, '')"),
            unique=True,
            sqlite_where=text("category = 'private' AND status = 'active'"),
            postgresql_where=text("category = 'private' AND status = 'active'"),
        ),
    )

    # One fact in the user's own words, whitespace-normalized, at most 500 chars.
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="other")
    # When the memory reaches the model, and its display label (ADR-0060). A writer
    # that names neither gets them from ``category`` (``default_domain`` /
    # ``default_kind``), so the private-fact and money writers keep working unchanged.
    domain: Mapped[str] = mapped_column(
        String(12), nullable=False, default=_domain_default, server_default="looked_up"
    )
    kind: Mapped[str] = mapped_column(
        String(12), nullable=False, default=_kind_default, server_default="fact"
    )
    # The owner's own words the memory came from (chat, journal or block feedback).
    source_quote: Mapped[str | None] = mapped_column(String(1000), nullable=True)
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
    # Private facts only (#543): which vocabulary field, its scope (account id,
    # institution name or CAS scope; ``None`` when unscoped) and the Fernet-encrypted
    # value. Never serialized, never logged.
    private_field: Mapped[str | None] = mapped_column(String(24), nullable=True)
    private_scope: Mapped[str | None] = mapped_column(String(80), nullable=True)
    value_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    def __repr__(self) -> str:
        return f"Memory(id={self.id!r}, category={self.category!r}, domain={self.domain!r})"
