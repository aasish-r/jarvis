from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Text, text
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


# --- Journal notes (#549, ADR-0059) ------------------------------------------
#
# A journal note is one thing Jarvis took from an entry, shown in the Journal
# margin level with the line that caused it. The reader (``app.ai.journal_reader``)
# writes notes; the journal notes service (``journal/notes.py``) lists them and
# runs the owner's taps. State machine:
#
#   done      --undo via /api/conversation/actions/{id}/undo--> undone
#   needs_ok  --a choice tapped or later writing settles it,
#               and the applied write left an AssistantAction--> done
#   needs_ok  --settled, but the write left nothing to undo
#               (an approved destructive action)-------------> resolved
#   needs_ok  --a "leave it" choice tapped, or the staged
#               PendingAction rejected or expired-----------> declined
#
# ``undone``, ``resolved`` and ``declined`` are terminal. ``resolved`` and
# ``declined`` for a staged action are read from that PendingAction's own
# ``resolution``. A later read may *correct* a ``done`` note in place (the
# source line was edited: "Friday" to "Saturday") by rewriting
# ``source_line``/``label``; ``assistant_action_id`` keeps the note's original
# action, so Undo reverses what the note first did. Deleting a line never moves
# a note to ``undone`` by itself (AC11).

NOTE_STATE_DONE = "done"
NOTE_STATE_NEEDS_OK = "needs_ok"
NOTE_STATE_UNDONE = "undone"
NOTE_STATE_RESOLVED = "resolved"
NOTE_STATE_DECLINED = "declined"
NOTE_STATES = (
    NOTE_STATE_DONE,
    NOTE_STATE_NEEDS_OK,
    NOTE_STATE_UNDONE,
    NOTE_STATE_RESOLVED,
    NOTE_STATE_DECLINED,
)
NOTE_OPEN_STATES = (NOTE_STATE_NEEDS_OK,)
NOTE_TERMINAL_STATES = (NOTE_STATE_UNDONE, NOTE_STATE_RESOLVED, NOTE_STATE_DECLINED)


class JournalNote(OwnedBase, TimestampMixin):
    """One thing Jarvis took from a journal entry, for the Journal margin.

    Writers: the reader creates every note and moves ``needs_ok`` notes it can
    settle from later writing; the notes service moves a note when the owner
    taps a choice, and derives ``undone`` from the linked AssistantAction's own
    status. Readers: ``GET /api/journal/{date}/notes`` (T3) and the journal page's
    margin (T5), which places each note level with ``source_line``.

    Fields:

    - ``entry_date`` / ``input_source_id``: the entry (one per user-local day).
    - ``source_line``: the exact owner-written line that caused the note, copied
      verbatim from the entry text (never an asked line). The margin anchors on
      it by text match; if the line is gone the note floats to the end.
    - ``state``: one of ``NOTE_STATES``, transitions above.
    - ``label``: the note's one-line text ("Logged a 5k run", "Call Mum: when?").
      The reader writes it; the notes service may re-label from the live record
      (``ref_type``/``ref_id``) so a change agreed in Discuss shows here.
    - ``ref_type`` / ``ref_id``: the record the note is about (``task`` + id,
      ``workout`` + id, ...), when one exists. Empty for a needs_ok note that has
      not created anything yet.
    - ``assistant_action_id``: the reversible write that applied this note; the
      undo route reverses it. Set on ``done`` (and kept on ``undone``); a
      correction keeps the original.
    - ``pending_action_id``: the destructive write the trust spine staged for this
      note; approve/reject reuse ``/api/conversation/pending-actions/{id}/...``
      and record the row's ``resolution``. Not a foreign key, so the note keeps
      the id as history whatever happens to the row.
    - ``choices``: the one-tap choices of an unclear ``needs_ok`` note, a list of
      ``JournalNoteChoice`` dicts (see ``journal/schemas.py``); empty otherwise.
      A note has choices or a pending action, never both.
    - ``chosen_choice_id``: the choice the owner tapped (or the reader settled
      on from later writing), once one ran.
    - ``settled_line``: the owner-written line whose writing settled a ``needs_ok``
      note ("Calling Mum on Sunday after lunch."), when later writing did it.
      Context for the reader, so an edit to either line corrects the note's
      action; the margin stays anchored to ``source_line``. Cleared when a
      correction moves ``source_line`` onto the edited line.
    """

    __tablename__ = "journal_notes"
    __table_args__ = (Index("ix_journal_notes_user_date", "user_id", "entry_date"),)

    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    input_source_id: Mapped[str] = mapped_column(ForeignKey("input_sources.id"), nullable=False)
    source_line: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(300), nullable=False)
    ref_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assistant_action_id: Mapped[str | None] = mapped_column(
        ForeignKey("assistant_actions.id"), nullable=True
    )
    pending_action_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    choices: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    chosen_choice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    settled_line: Mapped[str | None] = mapped_column(Text, nullable=True)
