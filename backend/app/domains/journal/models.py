from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

# The only receipt source today. The column exists because a receipt is meant to
# name *where* the auto-write came from, and the extraction materializer is not
# the only writer that could grow one (a future capture path would share the
# table rather than invent a second one).
RECEIPT_SOURCE_JOURNAL = "journal"


class ExtractionReceipt(OwnedBase, TimestampMixin):
    """One journal extraction run that created records, with its undo state.

    Exactly one row per run that materialized something, never one per item:
    ``items`` is the created-record list (``{entity_type, entity_id, label}``)
    and ``suggestion_count`` counts the pending suggestions the same run staged.
    Pending suggestions are counted, not listed as created — undoing a receipt
    must never resolve the bell on the user's behalf.

    ``undone_at`` is the receipt's own ledger: a receipt stays active (and
    readable on the journal read) until the user undoes it, at which point the
    created rows are reversed through their owning domain services. A second
    undo reports ``already_undone`` rather than guessing again.
    """

    __tablename__ = "extraction_receipts"
    __table_args__ = (
        Index(
            "ix_extraction_receipts_user_source",
            "user_id",
            "input_source_id",
        ),
    )

    source: Mapped[str] = mapped_column(String(50), nullable=False)
    input_source_id: Mapped[str] = mapped_column(ForeignKey("input_sources.id"), nullable=False)
    # [{entity_type, entity_id, label}] — the records this run created.
    items: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    suggestion_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
