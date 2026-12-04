"""Capabilities over the comments domain, from a note.

A Comment is an annotation on exactly one parent — a task or a note (ADR-0053).
Task comments already reach the Assistant through the task reads; this module
gives it the note half: read a note's comments and add one. A note is resolved
by id or by title/list with the same semantics ``notes.search`` uses, so the
Assistant can annotate a note it found in conversation without inventing a
second lookup vocabulary.

The reversible write declares an ``UndoSpec`` pointing at the hidden
``notes.delete_comment`` Capability: deleting the comment is the exact inverse
of adding it.
"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.ai.capabilities.notes import NoteSummary
from app.domains.comments import service as comments_service
from app.domains.notes import service as notes_service

_MAX_CANDIDATES = 5


async def _list_names(db, user_id: str) -> dict[str, str]:
    note_lists = await notes_service.list_note_lists(db, user_id)
    return {note_list.id: note_list.name for note_list in note_lists}


def _note_summary(note, list_names: dict[str, str]) -> NoteSummary:
    return NoteSummary(
        id=note.id,
        list_id=note.list_id,
        list_name=list_names.get(note.list_id, ""),
        title=note.title,
        body=note.body,
        url=note.url,
        is_favourite=note.is_favourite,
        tags=list(note.tags or []),
        comment_count=getattr(note, "comment_count", 0),
    )


async def _resolve_note(
    db,
    user_id: str,
    *,
    note_id: str | None,
    title: str | None,
    list_ref: str | None,
):
    """Resolve one note by id, or by title/list like ``notes.search``.

    Returns ``(note, candidates)``: a note when exactly one matched, otherwise
    the close candidates the model can ask the user about. An unknown id, list
    or title with no match returns ``(None, [])``.
    """
    if note_id:
        note = await notes_service.get_note(db, user_id, note_id)
        return (note, []) if note is not None else (None, [])

    list_id = None
    if list_ref:
        note_list = await notes_service.resolve_note_list(db, user_id, list_ref)
        if note_list is None:
            return None, []
        list_id = note_list.id
    query = (title or "").strip()
    if not query and list_id is None:
        return None, []

    notes = await notes_service.list_notes(db, user_id, list_id=list_id, query=query or None)
    exact = [note for note in notes if note.title.strip().casefold() == query.casefold()]
    if len(exact) == 1:
        return exact[0], []
    if len(notes) == 1:
        return notes[0], []
    list_names = await _list_names(db, user_id)
    return None, [_note_summary(note, list_names) for note in notes[:_MAX_CANDIDATES]]


def _clarification(candidates: list[NoteSummary]) -> tuple[bool, str | None]:
    """The question a note-less call returns: which note did the user mean?"""
    if candidates:
        names = ", ".join(f"'{note.title}' ({note.list_name})" for note in candidates)
        return True, f"Which note do you mean? {names}. Nothing was saved."
    return True, "I couldn't find that note. Search for it first, then try again."


class NoteCommentSummary(BaseModel):
    id: str
    body: str | None = None
    has_attachments: bool
    created_at: datetime
    source: str


class ReadNoteCommentsInput(BaseModel):
    note_id: str | None = Field(default=None, description="Id of the note; use when known.")
    title: str | None = Field(default=None, description="Note title or text to find.")
    list: str | None = Field(default=None, description="List name or id to narrow the find.")


class ReadNoteCommentsOutput(BaseModel):
    matched: bool
    note: NoteSummary | None = None
    comments: list[NoteCommentSummary] = Field(default_factory=list)
    candidates: list[NoteSummary] = Field(default_factory=list)


def _comment_summaries(comments) -> list[NoteCommentSummary]:
    return [
        NoteCommentSummary(
            id=comment.id,
            body=comment.body,
            has_attachments=bool(comment.attachments),
            created_at=comment.created_at,
            source=comment.source,
        )
        for comment in comments
    ]


@typed_runner(ReadNoteCommentsInput)
async def _run_read(context: CapabilityContext, params: ReadNoteCommentsInput) -> CapabilityResult:
    note, candidates = await _resolve_note(
        context.db,
        context.user_id,
        note_id=params.note_id,
        title=params.title,
        list_ref=params.list,
    )
    if note is None:
        output = ReadNoteCommentsOutput(matched=False, candidates=candidates)
        return CapabilityResult(output=output.model_dump(mode="json"))

    comments = await comments_service.list_comments(context.db, context.user_id, note_id=note.id)
    list_names = await _list_names(context.db, context.user_id)
    output = ReadNoteCommentsOutput(
        matched=True,
        note=_note_summary(note, list_names),
        comments=_comment_summaries(comments),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


read_note_comments_capability = Capability(
    name="notes.comments",
    description=(
        "Read a note's comments and photo annotations. Find the note with "
        "notes__search or pass its id/title + list; 'matched' false means no note "
        "was found."
    ),
    input_schema=ReadNoteCommentsInput,
    output_schema=ReadNoteCommentsOutput,
    permission_scope=PermissionScope.read,
    run=_run_read,
)


class CommentOnNoteInput(BaseModel):
    body: str = Field(description="The comment text, in the user's words.")
    note_id: str | None = Field(default=None, description="Id of the note; use when known.")
    title: str | None = Field(default=None, description="Note title or text to find.")
    list: str | None = Field(default=None, description="List name or id to narrow the find.")


class CommentOnNoteOutput(BaseModel):
    comment_id: str | None = None
    note_id: str | None = None
    note_title: str | None = None
    body: str | None = None
    needs_clarification: bool = False
    question: str | None = None
    candidates: list[NoteSummary] = Field(default_factory=list)


@typed_runner(CommentOnNoteInput)
async def _run_comment(context: CapabilityContext, params: CommentOnNoteInput) -> CapabilityResult:
    note, candidates = await _resolve_note(
        context.db,
        context.user_id,
        note_id=params.note_id,
        title=params.title,
        list_ref=params.list,
    )
    if note is None:
        needs_clarification, question = _clarification(candidates)
        output = CommentOnNoteOutput(
            needs_clarification=needs_clarification,
            question=question,
            candidates=candidates,
        )
        return CapabilityResult(output=output.model_dump(mode="json"))

    comment = await comments_service.create_comment(
        context.db,
        context.user_id,
        body=params.body,
        attachment_ids=[],
        source="ai",
        note_id=note.id,
    )
    output = CommentOnNoteOutput(
        comment_id=comment.id,
        note_id=note.id,
        note_title=note.title,
        body=comment.body,
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="notes.delete_comment", params={"comment_id": comment.id}),
    )


comment_on_note_capability = Capability(
    name="notes.comment",
    label="Comment on note",
    description=(
        "Add a comment (a thought, a thing to try, progress) to a note; find it "
        "with notes__search or pass its id/title + list. Applies immediately; "
        "undoable."
    ),
    input_schema=CommentOnNoteInput,
    output_schema=CommentOnNoteOutput,
    permission_scope=PermissionScope.write,
    run=_run_comment,
)


class DeleteNoteCommentInput(BaseModel):
    comment_id: str = Field(description="Id of the comment to delete.")


class DeleteNoteCommentOutput(BaseModel):
    comment_id: str
    deleted: bool = True


@typed_runner(DeleteNoteCommentInput)
async def _run_delete_comment(
    context: CapabilityContext, params: DeleteNoteCommentInput
) -> CapabilityResult:
    await comments_service.delete_comment(context.db, context.user_id, params.comment_id)
    output = DeleteNoteCommentOutput(comment_id=params.comment_id)
    return CapabilityResult(output=output.model_dump(mode="json"))


delete_note_comment_capability = Capability(
    name="notes.delete_comment",
    description=(
        "Internal: delete a note comment. Used only to undo adding one and never called directly."
    ),
    input_schema=DeleteNoteCommentInput,
    output_schema=DeleteNoteCommentOutput,
    permission_scope=PermissionScope.write,
    run=_run_delete_comment,
    hidden=True,
)
