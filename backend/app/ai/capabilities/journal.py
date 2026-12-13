"""Capabilities over the journal domain.

Thin wrappers over ``app.domains.journal.service``; no domain logic lives here.
Writing appends to the day's entry via the domain's ``append_entry`` (creating
the entry when it does not exist yet), so the user's existing words are never
overwritten. The write declares no ``UndoSpec``: journal text is the user's own
prose, and the only available reversal would be a content-truncating restore the
Assistant should not offer silently.

The reads (T2/#301) answer "what did I write?" from the stored entries:
``journal.read`` takes one local date or a window of at most 31 days, and
``journal.search`` is a case-insensitive substring search. Both are pure queries
— the domain helpers never schedule or run extraction — and return prose plus
the date/content shape the Journal page shows. No View Component is rendered.
"""

from datetime import date as DateType
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.domains.journal import notes as notes_service
from app.domains.journal import service as journal_service

# One read window is bounded so a single question never returns a whole journal.
MAX_READ_WINDOW_DAYS = 31


class AppendJournalInput(BaseModel):
    text: str = Field(
        min_length=1,
        description="The passage, in the user's own words.",
    )
    entry_date: DateType | None = Field(
        default=None,
        description="Entry day (YYYY-MM-DD); defaults to today.",
    )


class AppendJournalOutput(BaseModel):
    input_source_id: str
    date: DateType
    created: bool
    extraction_status: str
    appended_text: str
    entry_length: int


@typed_runner(AppendJournalInput)
async def _run_append(context: CapabilityContext, params: AppendJournalInput) -> CapabilityResult:
    entry_date = params.entry_date or context.today
    existing = await journal_service.get_entry(context.db, context.user_id, entry_date)
    entry = await journal_service.append_entry(context.db, context.user_id, entry_date, params.text)
    output = AppendJournalOutput(
        input_source_id=entry.id,
        date=entry.date,
        created=existing is None,
        extraction_status=entry.extraction_status,
        appended_text=params.text,
        entry_length=len(entry.content),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


journal_append_capability = Capability(
    name="journal.append",
    label="Add journal entry",
    description=(
        "Append a passage to the user's journal for a day, creating the day's "
        "entry if needed. For a note in a list use notes__add. Applies immediately; "
        "not undoable."
    ),
    input_schema=AppendJournalInput,
    output_schema=AppendJournalOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_append,
)


# --- reads (T2/#301) --------------------------------------------------------


class JournalEntryRead(BaseModel):
    date: DateType
    content: str
    extraction_status: str


class JournalReadInput(BaseModel):
    date: DateType | None = Field(
        default=None,
        description="One local date (YYYY-MM-DD); defaults to today.",
    )
    start_date: DateType | None = Field(
        default=None,
        description="Window start (inclusive); pair with end_date.",
    )
    end_date: DateType | None = Field(
        default=None,
        description="Window end (inclusive); the window is at most 31 days.",
    )

    @model_validator(mode="after")
    def check_shape(self) -> "JournalReadInput":
        if self.date is not None:
            if self.start_date is not None or self.end_date is not None:
                raise ValueError("pass either date or a start_date/end_date window, not both")
            return self
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("a window needs both start_date and end_date")
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("end_date must not be before start_date")
            if (self.end_date - self.start_date).days >= MAX_READ_WINDOW_DAYS:
                raise ValueError("a journal read covers at most 31 days")
        return self


class JournalReadOutput(BaseModel):
    from_date: DateType
    to_date: DateType
    found: bool
    entries: list[JournalEntryRead]
    text: str


def _entry_read(entry) -> JournalEntryRead:
    return JournalEntryRead(
        date=entry.date,
        content=entry.content,
        extraction_status=entry.extraction_status,
    )


def _read_text(
    from_date: DateType, to_date: DateType, entries: list[JournalEntryRead], *, single: bool
) -> str:
    if not entries:
        if single:
            return f"Nothing written in the journal for {from_date.isoformat()}."
        return (
            f"Nothing written in the journal between {from_date.isoformat()} "
            f"and {to_date.isoformat()}."
        )
    if single:
        return f"Journal entry for {entries[0].date.isoformat()}:\n\n{entries[0].content}"
    sections = [f"**{entry.date.isoformat()}**\n\n{entry.content}" for entry in entries]
    return (
        f"Journal entries from {from_date.isoformat()} to {to_date.isoformat()} "
        f"(oldest first):\n\n" + "\n\n".join(sections)
    )


@typed_runner(JournalReadInput)
async def _run_read(context: CapabilityContext, params: JournalReadInput) -> CapabilityResult:
    single_date = params.date is not None or (params.start_date is None and params.end_date is None)
    if single_date:
        day = params.date or context.today
        from_date = to_date = day
        entry = await journal_service.get_entry(context.db, context.user_id, day)
        entries = [_entry_read(entry)] if entry is not None else []
    else:
        assert params.start_date is not None and params.end_date is not None
        from_date, to_date = params.start_date, params.end_date
        entries = [
            _entry_read(entry)
            for entry in await journal_service.list_entries(
                context.db, context.user_id, from_date, to_date
            )
        ]
    output = JournalReadOutput(
        from_date=from_date,
        to_date=to_date,
        found=bool(entries),
        entries=entries,
        text=_read_text(from_date, to_date, entries, single=single_date),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


journal_read_capability = Capability(
    name="journal.read",
    description=(
        "Read the user's journal entries for one local date or a window of at most "
        "31 days (defaults to today). Read-only; never triggers extraction."
    ),
    input_schema=JournalReadInput,
    output_schema=JournalReadOutput,
    permission_scope=PermissionScope.read,
    run=_run_read,
)


class JournalSearchInput(BaseModel):
    query: str = Field(
        min_length=1,
        description="Text to find; case-insensitive substring.",
    )
    limit: int = Field(default=20, ge=1, le=20, description="Max matches (≤20).")

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be blank")
        return stripped


class JournalSearchMatch(BaseModel):
    date: DateType
    snippet: str


class JournalSearchOutput(BaseModel):
    query: str
    count: int
    matches: list[JournalSearchMatch]
    text: str


def _snippet(content: str, query: str, width: int = 80) -> str:
    """The match with a little context, never the whole entry."""
    flat = " ".join(content.split())
    index = flat.lower().find(query.lower())
    if index < 0:
        head = flat[: width * 2]
        return head + ("…" if len(flat) > len(head) else "")
    start = max(0, index - width)
    end = min(len(flat), index + len(query) + width)
    return ("…" if start > 0 else "") + flat[start:end] + ("…" if end < len(flat) else "")


@typed_runner(JournalSearchInput)
async def _run_search(context: CapabilityContext, params: JournalSearchInput) -> CapabilityResult:
    entries = await journal_service.search_entries(
        context.db, context.user_id, params.query, limit=params.limit
    )
    matches = [
        JournalSearchMatch(date=entry.date, snippet=_snippet(entry.content, params.query))
        for entry in entries
    ]
    if matches:
        body = "\n\n".join(f"**{match.date.isoformat()}** — {match.snippet}" for match in matches)
        text = (
            f"Found {len(matches)} journal entries matching {params.query!r} "
            f"(newest first):\n\n{body}"
        )
    else:
        text = f"No journal entries match {params.query!r}."
    output = JournalSearchOutput(
        query=params.query,
        count=len(matches),
        matches=matches,
        text=text,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


journal_search_capability = Capability(
    name="journal.search",
    description=(
        "Search the user's journal for a case-insensitive text match, newest first, "
        "with a date and snippet per result (max 20). Read-only."
    ),
    input_schema=JournalSearchInput,
    output_schema=JournalSearchOutput,
    permission_scope=PermissionScope.read,
    run=_run_search,
)


# --- settling a margin note from the Conversation (#575) -----------------------


class SettleNoteInput(BaseModel):
    note_id: str = Field(
        min_length=1,
        description=(
            "The journal note's id, from the reference the owner sent with Discuss "
            "(the text after 'note id')."
        ),
    )
    action: Literal["accept", "dismiss"] = Field(
        description=(
            "accept: apply what Jarvis suggested for the note. dismiss: leave the note alone."
        )
    )
    choice_id: str | None = Field(
        default=None,
        description="Which of the note's choices to accept, when it has more than one.",
    )
    changes: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Accept only: parameters to change before applying, merged over the "
            "suggested ones (for example a different due_date or title)."
        ),
    )


class SettleNoteOutput(BaseModel):
    settled: bool
    message: str
    note_id: str
    state: str | None = None


@typed_runner(SettleNoteInput)
async def _run_settle_note(context: CapabilityContext, params: SettleNoteInput) -> CapabilityResult:
    from app.ai.capabilities import get_capability_registry

    outcome = await notes_service.settle(
        context.db,
        context.user_id,
        params.note_id,
        params.action,
        get_capability_registry(),
        choice_id=params.choice_id,
        params=params.changes,
    )
    output = SettleNoteOutput(
        settled=outcome.changed,
        message=outcome.message,
        note_id=params.note_id,
        state=outcome.note.state if outcome.note else None,
    )
    undo = UndoSpec("journal.restore_note", outcome.undo_params) if outcome.changed else None
    return CapabilityResult(output=output.model_dump(mode="json"), undo=undo)


journal_settle_note_capability = Capability(
    name="journal.settle_note",
    label="Settle journal note",
    description=(
        "Settle a Journal margin note that needs the owner's OK: accept it (optionally "
        "with changes, for example a different date) or dismiss it. Use the note id from "
        "the Discuss reference. If the note is already settled or missing, nothing "
        "changes and the message says so. Undoable."
    ),
    input_schema=SettleNoteInput,
    output_schema=SettleNoteOutput,
    permission_scope=PermissionScope.write,
    run=_run_settle_note,
)


class RestoreNoteInput(BaseModel):
    note_id: str
    snapshot: dict[str, Any]
    inner_undo: dict[str, Any] | None = None


class RestoreNoteOutput(BaseModel):
    restored: bool


@typed_runner(RestoreNoteInput)
async def _run_restore_note(
    context: CapabilityContext, params: RestoreNoteInput
) -> CapabilityResult:
    from app.ai.capabilities import get_capability_registry

    restored = await notes_service.restore(
        context.db,
        context.user_id,
        params.note_id,
        params.snapshot,
        params.inner_undo,
        get_capability_registry(),
    )
    return CapabilityResult(output=RestoreNoteOutput(restored=restored).model_dump(mode="json"))


# Hidden: only a settle's UndoSpec points here.
journal_restore_note_capability = Capability(
    name="journal.restore_note",
    description="Put a settled journal note back as it was. Internal undo.",
    input_schema=RestoreNoteInput,
    output_schema=RestoreNoteOutput,
    permission_scope=PermissionScope.write,
    hidden=True,
    run=_run_restore_note,
)
