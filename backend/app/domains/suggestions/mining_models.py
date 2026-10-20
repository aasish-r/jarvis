"""Dedupe marker for journal mining (#181).

The signal-state row is keyed ``(user, kind, ref_type, ref_id)`` and holds no
content hash, and ``CoachingSignalState`` cannot grow a column in this slice
(no migration). Journal mining therefore keeps its own tiny row instead of
overloading state: one row per ``(user, journal entry)`` recording which version
of the entry text was already mined.

The rule is "never mine an unchanged entry": if the stored hash matches the
current content the pass is a no-op; editing the entry changes the hash, so the
next pass re-mines only that entry. One row per entry is enough because mining
takes at most one promise and one candidate from one entry.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class JournalMineMarker(OwnedBase):
    """The content hash of the journal entry text a mining pass already saw."""

    __tablename__ = "journal_mine_markers"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "input_source_id",
            name="uq_journal_mine_markers_user_source",
        ),
        Index("ix_journal_mine_markers_user", "user_id"),
    )

    input_source_id: Mapped[str] = mapped_column(ForeignKey("input_sources.id"), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mined_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
