"""Persistence for the daily digest (#186), kept out of ``coaching/models.py``.

A digest item is one observation the coach chose to raise at journal time
(Ruling 20, tier 2). It is deliberately a *copy* of the signal's wording, not a
live read: the daily summary is generated once and must keep showing what was
noticed that day even after the underlying data changes. ``kind`` plus the
typed ref are the signal identity, so the same condition cannot appear twice in
one day; ``carried_from`` is the only carry-over bookkeeping — an item with it
set may never be carried again.

Since #549 (ADR-0059) the same rows are the journal page's **Journal prompts**:
``source`` says who asked (``coach`` for a signal, ``journal`` for a reflective
question the Assistant raised while reading the entry), and two statuses join
the Android ``answered``/``expired`` path: ``accepted`` (the owner tapped the
prompt and its "Jarvis asked" line was written into the entry) and ``retired``
(a later read found the owner's writing already answered it).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase

# Who raised the prompt. ``coach``: the digest assembler copied a coaching
# signal (``kind`` is the signal kind, ``ref_*`` its typed ref). ``journal``: the
# journal reader asked a reflective question (``kind`` is
# ``JOURNAL_PROMPT_KIND``, ``ref_type`` is ``JOURNAL_PROMPT_REF_TYPE`` and
# ``ref_id`` is a reader-chosen stable key, e.g. a short hash of the question,
# so the day's unique key still holds).
DIGEST_SOURCE_COACH = "coach"
DIGEST_SOURCE_JOURNAL = "journal"
DIGEST_SOURCES = (DIGEST_SOURCE_COACH, DIGEST_SOURCE_JOURNAL)
JOURNAL_PROMPT_KIND = "journal_question"
JOURNAL_PROMPT_REF_TYPE = "journal"

# Status lifecycle. ``pending`` is the only open status and the only one the
# prompt list shows. Writers:
#   pending -> answered  Android Done/Dropped (``answer_digest_item``), unchanged
#   pending -> accepted  the journal page tapped it; its asked line is in the entry
#   pending -> retired   the journal reader found later writing answers it
#   pending -> expired   the day closed unanswered (carry-over makes one copy
#                        with ``carried_from`` set; that copy is never carried again)
DIGEST_STATUS_PENDING = "pending"
DIGEST_STATUS_ANSWERED = "answered"
DIGEST_STATUS_EXPIRED = "expired"
DIGEST_STATUS_ACCEPTED = "accepted"
DIGEST_STATUS_RETIRED = "retired"
DIGEST_STATUSES = (
    DIGEST_STATUS_PENDING,
    DIGEST_STATUS_ANSWERED,
    DIGEST_STATUS_EXPIRED,
    DIGEST_STATUS_ACCEPTED,
    DIGEST_STATUS_RETIRED,
)


class CoachingDigestItem(OwnedBase):
    """One answerable observation in a user-local day's digest.

    ``ref_type``/``ref_id`` use the same empty-string sentinel as
    ``CoachingSignalState`` so the unique key behaves identically on SQLite and
    Postgres (NULLs are distinct in both). ``status`` is ``pending`` until the
    user answers it, then ``answered``; an unanswered item is ``expired`` when
    the day closes; the journal page adds ``accepted`` and ``retired`` (see
    ``DIGEST_STATUSES``). ``source`` is ``coach`` or ``journal``; a journal
    prompt keeps ``statement`` empty and puts its whole wording in ``question``.
    ``answer_reason`` is one of the closed eight coaching reasons; the
    done/dropped outcome itself is fed to the signal framework, where the
    coach's outcome vocabulary lives.
    """

    __tablename__ = "coaching_digest_items"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "day",
            "kind",
            "ref_type",
            "ref_id",
            name="uq_coaching_digest_items_user_day_signal",
        ),
        Index(
            "ix_coaching_digest_items_user_day_status",
            "user_id",
            "day",
            "status",
        ),
    )

    day: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    ref_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    carried_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    answer_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=DIGEST_SOURCE_COACH,
        server_default=text("'coach'"),
    )


__all__ = [
    "DIGEST_SOURCES",
    "DIGEST_SOURCE_COACH",
    "DIGEST_SOURCE_JOURNAL",
    "DIGEST_STATUSES",
    "DIGEST_STATUS_ACCEPTED",
    "DIGEST_STATUS_ANSWERED",
    "DIGEST_STATUS_EXPIRED",
    "DIGEST_STATUS_PENDING",
    "DIGEST_STATUS_RETIRED",
    "JOURNAL_PROMPT_KIND",
    "JOURNAL_PROMPT_REF_TYPE",
    "CoachingDigestItem",
]
