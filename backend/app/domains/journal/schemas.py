from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class JournalSave(BaseModel):
    text: str


class JournalSaveResponse(BaseModel):
    input_source_id: str
    saved_at: datetime


class JournalReceiptItem(BaseModel):
    entity_type: str
    entity_id: str
    label: str


class AutoAddedReceipt(BaseModel):
    """What one active extraction receipt added, as the Journal reads it."""

    receipt_id: str
    count: int
    items: list[JournalReceiptItem]
    suggestion_count: int


class JournalEntryResponse(BaseModel):
    input_source_id: str
    text: str
    date: date
    extraction_status: str
    saved_at: datetime
    # Present only when an active receipt exists for this entry; the journal
    # list read leaves it unset.
    auto_added: AutoAddedReceipt | None = None


class ExtractResponse(BaseModel):
    suggestion_count: int


class JournalDatesResponse(BaseModel):
    dates: list[date]


class ReceiptUndoItem(BaseModel):
    entity_type: str
    entity_id: str
    label: str
    # removed | kept | missing | unsupported
    status: str
    detail: str | None = None


class ReceiptUndoResponse(BaseModel):
    receipt_id: str
    # undone | already_undone
    status: str
    removed: int
    kept: int
    failed: int
    items: list[ReceiptUndoItem]


# --- Journal margin and prompts (#549, ADR-0059) -----------------------------
#
# Shapes only; the routes are built by T3 (notes) and T4 (prompts). Paths:
#
#   GET  /api/journal/{date}/notes                 -> JournalNotesResponse
#   POST /api/journal/notes/{note_id}/choose       JournalNoteChooseRequest
#                                                  -> JournalNoteResponse
#   GET  /api/coaching/digest/prompts?date=YYYY-MM-DD -> JournalPromptsResponse
#   POST /api/coaching/digest/{item_id}/accept     -> JournalPromptAcceptResponse
#
# Undo a done note: POST /api/conversation/actions/{assistant_action_id}/undo.
# Approve/reject a staged destructive note:
#   POST /api/conversation/pending-actions/{pending_action_id}/approve|reject.
# Neither touches the note directly; the notes read derives ``undone`` from the
# action and ``resolved``/``declined`` from the pending action's outcome.

JournalNoteState = Literal["done", "needs_ok", "undone", "resolved", "declined"]
"""Mirrors ``journal.models.NOTE_STATES``; transitions are documented there."""


class JournalNoteChoice(BaseModel):
    """One one-tap choice on an unclear ``needs_ok`` note.

    Written by the journal reader into ``JournalNote.choices`` (as a dict); run
    by ``POST /api/journal/notes/{note_id}/choose``, which executes
    ``capability`` with ``params`` through the trust spine exactly as a
    Conversation turn would, then moves the note to ``done`` (or ``resolved``
    when the write left nothing to undo). ``capability=None`` is the "leave it"
    choice: it runs nothing and the note becomes ``declined``.

    Example for "call Mum this weekend"::

        {"id": "sat", "label": "Saturday", "capability": "tasks.create",
         "params": {"title": "Call Mum", "due_date": "2026-11-28"}}
    """

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)
    capability: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class JournalNoteResponse(BaseModel):
    """One Journal margin note, as the journal page renders it.

    The page places it level with ``source_line`` (matched against the entry's
    lines). ``done`` with ``assistant_action_id`` shows Undo · Discuss;
    ``needs_ok`` with ``choices`` shows the choices; ``needs_ok`` with
    ``pending_action_id`` shows Approve / Reject; the terminal states show the
    label quietly with their state.
    """

    id: str
    date: date
    source_line: str
    state: JournalNoteState
    label: str
    ref_type: str | None = None
    ref_id: str | None = None
    assistant_action_id: str | None = None
    pending_action_id: str | None = None
    choices: list[JournalNoteChoice] = Field(default_factory=list)
    chosen_choice_id: str | None = None
    created_at: datetime
    updated_at: datetime


class JournalNotesResponse(BaseModel):
    """Every note on one day's entry, oldest first (the margin's order)."""

    date: date
    notes: list[JournalNoteResponse]


class JournalNoteChooseRequest(BaseModel):
    """The tapped choice; must be one of the note's ``choices`` ids."""

    choice_id: str = Field(min_length=1, max_length=64)


JournalPromptSource = Literal["coach", "journal"]
"""Mirrors ``coaching.digest_models.DIGEST_SOURCES``."""


class JournalPromptResponse(BaseModel):
    """One open Journal prompt: a question that names its subject.

    Backed by a ``pending`` ``coaching_digest_items`` row. ``source`` says who
    asked: ``coach`` (a coaching signal; ``kind`` is the signal kind) or
    ``journal`` (a reflective question from the journal reader). Carry-over is
    server bookkeeping and deliberately not exposed: the page shows no date.
    """

    id: str
    source: JournalPromptSource
    kind: str
    question: str


class JournalPromptsResponse(BaseModel):
    """A day's open prompts: up to three coach prompts, then journal prompts.

    Never includes an accepted, answered, retired or expired row. The page shows
    them above the editor while the entry is empty and below the text otherwise.
    """

    date: date
    prompts: list[JournalPromptResponse]


class JournalPromptAcceptResponse(BaseModel):
    """The prompt is now ``accepted``; ``line`` is what the page writes in.

    ``line`` is ``asked_lines.format_asked_line(question)``; the page appends it
    with ``appendAskedLine`` and saves the entry as usual.
    """

    prompt_id: str
    line: str
