"""Capabilities over the notes domain.

Thin wrappers over `app.domains.notes.service`; no domain logic lives here. The
search Capability surfaces the `notes.list` View Component from real note rows,
and every reversible write declares an ``UndoSpec`` so the Assistant can offer
undo.
"""

from collections import Counter

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityPreview,
    CapabilityResult,
    ConfirmationItem,
    PermissionScope,
    UndoSpec,
    typed_previewer,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.domains.notes import service as notes_service


class NoteSummary(BaseModel):
    id: str
    list_id: str
    list_name: str
    title: str
    body: str
    url: str | None = None
    is_favourite: bool
    tags: list[str] = Field(default_factory=list)
    # The notes service attaches a dynamic ``comment_count`` to its rows (the
    # tasks-service precedent) so the read-only Pane can render the comment chip.
    # It is not on the ORM model, so a note built by an older code path still
    # serializes 0 rather than failing.
    comment_count: int = 0


class NoteListIndexEntry(BaseModel):
    id: str
    name: str
    count: int


class TagIndexEntry(BaseModel):
    tag: str
    count: int


class SearchNotesInput(BaseModel):
    query: str | None = Field(
        default=None,
        description="Matched against list names, titles, bodies, and tags.",
    )
    favourites_only: bool = Field(default=False, description="Only starred notes.")
    tags: list[str] | None = Field(
        default=None,
        description="Narrow to notes carrying every tag (case-insensitive).",
    )
    list: str | None = Field(default=None, description="List name or id to search within.")


class SearchNotesOutput(BaseModel):
    query: str | None
    list_name: str | None
    matched: bool
    total: int
    lists: list[NoteListIndexEntry]
    tags: list[TagIndexEntry]
    notes: list[NoteSummary]


@typed_runner(SearchNotesInput)
async def _run_search(context: CapabilityContext, params: SearchNotesInput) -> CapabilityResult:
    note_lists = await notes_service.list_note_lists(context.db, context.user_id)
    all_notes = await notes_service.list_notes(context.db, context.user_id)
    counts = Counter(note.list_id for note in all_notes)
    list_names = {note_list.id: note_list.name for note_list in note_lists}

    # The tag index is the same vocabulary read the UI uses (service.list_tags),
    # so casing and ordering stay consistent across both surfaces.
    tag_index = [
        TagIndexEntry(tag=entry["tag"], count=entry["count"])
        for entry in await notes_service.list_tags(context.db, context.user_id)
    ]

    resolved = None
    if params.list:
        resolved = await notes_service.resolve_note_list(context.db, context.user_id, params.list)
        notes = (
            await notes_service.list_notes(
                context.db,
                context.user_id,
                list_id=resolved.id,
                favourites_only=params.favourites_only,
                query=params.query,
                tags=params.tags,
            )
            if resolved is not None
            else []
        )
    else:
        notes = await notes_service.list_notes(
            context.db,
            context.user_id,
            favourites_only=params.favourites_only,
            query=params.query,
            tags=params.tags,
        )

    summaries = [
        NoteSummary(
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
        for note in notes
    ]
    output = SearchNotesOutput(
        query=params.query,
        list_name=resolved.name if resolved is not None else None,
        matched=bool(summaries),
        total=len(summaries),
        lists=[
            NoteListIndexEntry(
                id=note_list.id, name=note_list.name, count=counts.get(note_list.id, 0)
            )
            for note_list in note_lists
        ],
        tags=tag_index,
        notes=summaries,
    )
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            render(
                component_id="notes.list",
                title=resolved.name if resolved is not None else None,
                params=payload,
            )
        ],
    )


search_notes_capability = Capability(
    name="notes.search",
    description=(
        "Search saved notes and lists, favourites first. Call before suggesting "
        "saved items; 'matched' false means nothing found. For a daily reflection "
        "use journal__append."
    ),
    input_schema=SearchNotesInput,
    output_schema=SearchNotesOutput,
    permission_scope=PermissionScope.read,
    core=True,
    run=_run_search,
)


class LinkedTaskRef(BaseModel):
    id: str
    title: str


class NoteListSummary(BaseModel):
    id: str
    name: str
    description: str
    note_count: int
    linked_tasks: list[LinkedTaskRef]


class ListNoteListsInput(BaseModel):
    pass


class ListNoteListsOutput(BaseModel):
    lists: list[NoteListSummary]


@typed_runner(ListNoteListsInput)
async def _run_lists(context: CapabilityContext, params: ListNoteListsInput) -> CapabilityResult:
    note_lists = await notes_service.list_note_lists(context.db, context.user_id)
    counts = Counter(
        note.list_id for note in await notes_service.list_notes(context.db, context.user_id)
    )
    summaries = []
    for note_list in note_lists:
        linked = await notes_service.list_linked_tasks(context.db, context.user_id, note_list.id)
        summaries.append(
            NoteListSummary(
                id=note_list.id,
                name=note_list.name,
                description=note_list.description,
                note_count=counts.get(note_list.id, 0),
                linked_tasks=[LinkedTaskRef(id=task.id, title=task.title) for task in linked],
            )
        )
    output = ListNoteListsOutput(lists=summaries)
    return CapabilityResult(output=output.model_dump(mode="json"))


list_note_lists_capability = Capability(
    name="notes.lists",
    description=("List the user's note lists with note counts and linked tasks."),
    input_schema=ListNoteListsInput,
    output_schema=ListNoteListsOutput,
    permission_scope=PermissionScope.read,
    run=_run_lists,
)


class AddNoteInput(BaseModel):
    title: str = Field(description="The note itself, in the user's words.")
    body: str = Field(default="", description="Optional extra detail.")
    url: str | None = Field(default=None, description="Optional link.")
    favourite: bool = Field(default=False, description="Star the note.")
    tags: list[str] = Field(
        default_factory=list,
        description="Free-form tags, e.g. 'tried'; reuse existing tags when they fit.",
    )
    list: str = Field(
        description="List name or id; created if it does not exist.",
    )


class AddNoteOutput(BaseModel):
    note_id: str
    list_id: str
    list_name: str
    title: str
    is_favourite: bool
    tags: list[str] = Field(default_factory=list)


@typed_runner(AddNoteInput)
async def _run_add(context: CapabilityContext, params: AddNoteInput) -> CapabilityResult:
    note_list = await notes_service.get_or_create_note_list(
        context.db, context.user_id, params.list
    )
    note = await notes_service.create_note(
        context.db,
        context.user_id,
        {
            "list_id": note_list.id,
            "title": params.title,
            "body": params.body,
            "url": params.url,
            "is_favourite": params.favourite,
            "tags": params.tags,
        },
    )
    output = AddNoteOutput(
        note_id=note.id,
        list_id=note_list.id,
        list_name=note_list.name,
        title=note.title,
        is_favourite=note.is_favourite,
        tags=list(note.tags or []),
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="notes.delete", params={"note_id": note.id}),
    )


add_note_capability = Capability(
    name="notes.add",
    label="Add note",
    description=(
        "Save one note — a candidate item the user is considering, or reference "
        "material — to a list, creating it if needed: one call per item, never one "
        "note that lists several. Search first and reuse an existing list. For a "
        "journal entry use journal__append; for a lesson use memory__remember. "
        "Applies immediately; undoable."
    ),
    input_schema=AddNoteInput,
    output_schema=AddNoteOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_add,
)


class TagNoteInput(BaseModel):
    note_id: str = Field(description="Id of the note; resolve it with notes__search first.")
    add_tags: list[str] | None = Field(
        default=None,
        description="Tags to add, e.g. 'tried'; existing spellings are reused.",
    )
    remove_tags: list[str] | None = Field(
        default=None, description="Tags to remove, matched case-insensitively."
    )


class TagNoteOutput(BaseModel):
    note_id: str
    tags: list[str]


@typed_runner(TagNoteInput)
async def _run_tag(context: CapabilityContext, params: TagNoteInput) -> CapabilityResult:
    note = await notes_service.get_note(context.db, context.user_id, params.note_id)
    if note is None:
        raise ValueError(f"note '{params.note_id}' not found")

    previous = list(note.tags or [])
    remove_keys = {
        tag.strip().casefold() for tag in (params.remove_tags or []) if tag and tag.strip()
    }
    kept = [tag for tag in previous if tag.casefold() not in remove_keys]
    seen = {tag.casefold() for tag in kept}
    new_tags = list(kept)
    for raw in params.add_tags or []:
        tag = (raw or "").strip()
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        new_tags.append(tag)

    note = await notes_service.update_note(context.db, note, {"tags": new_tags})
    tags = list(note.tags or [])
    output = TagNoteOutput(note_id=note.id, tags=tags)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(
            capability="notes.tag",
            params={"note_id": note.id, "add_tags": previous, "remove_tags": tags},
        ),
    )


tag_note_capability = Capability(
    name="notes.tag",
    label="Tag note",
    description=(
        "Add and/or remove tags on a note, reusing existing tags ('that recipe "
        "was great'). Applies immediately; undoable."
    ),
    input_schema=TagNoteInput,
    output_schema=TagNoteOutput,
    permission_scope=PermissionScope.write,
    run=_run_tag,
)


class CreateNoteListInput(BaseModel):
    name: str = Field(description="Name of the new note list.")
    description: str = Field(default="", description="Optional description.")


class CreateNoteListOutput(BaseModel):
    list_id: str
    name: str


@typed_runner(CreateNoteListInput)
async def _run_create_list(
    context: CapabilityContext, params: CreateNoteListInput
) -> CapabilityResult:
    note_list = await notes_service.create_note_list(
        context.db, context.user_id, params.name, params.description
    )
    output = CreateNoteListOutput(list_id=note_list.id, name=note_list.name)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="notes.delete_list", params={"list_id": note_list.id}),
    )


create_note_list_capability = Capability(
    name="notes.create_list",
    label="Add note list",
    description=("Create an empty note list. Applies immediately; undoable."),
    input_schema=CreateNoteListInput,
    output_schema=CreateNoteListOutput,
    permission_scope=PermissionScope.write,
    run=_run_create_list,
)


class LinkNoteListInput(BaseModel):
    list: str = Field(description="List name or id.")
    task_id: str = Field(description="Id of the task; resolve it with tasks__list first.")


class LinkNoteListOutput(BaseModel):
    list_id: str
    list_name: str
    task_id: str


@typed_runner(LinkNoteListInput)
async def _run_link(context: CapabilityContext, params: LinkNoteListInput) -> CapabilityResult:
    note_list = await notes_service.resolve_note_list(context.db, context.user_id, params.list)
    if note_list is None:
        raise ValueError(f"list '{params.list}' not found")
    await notes_service.link_task(context.db, context.user_id, note_list, params.task_id)
    output = LinkNoteListOutput(
        list_id=note_list.id, list_name=note_list.name, task_id=params.task_id
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(
            capability="notes.unlink", params={"list": note_list.id, "task_id": params.task_id}
        ),
    )


link_note_list_capability = Capability(
    name="notes.link",
    label="Link note list",
    description=("Link a note list to a task. Applies immediately; undoable."),
    input_schema=LinkNoteListInput,
    output_schema=LinkNoteListOutput,
    permission_scope=PermissionScope.write,
    run=_run_link,
)


class UnlinkNoteListInput(BaseModel):
    list: str = Field(description="Name (or id) of the note list to unlink.")
    task_id: str = Field(description="Id of the task to unlink.")


class UnlinkNoteListOutput(BaseModel):
    list_id: str
    list_name: str
    task_id: str


@typed_runner(UnlinkNoteListInput)
async def _run_unlink(context: CapabilityContext, params: UnlinkNoteListInput) -> CapabilityResult:
    note_list = await notes_service.resolve_note_list(context.db, context.user_id, params.list)
    if note_list is None:
        raise ValueError(f"list '{params.list}' not found")
    await notes_service.unlink_task(context.db, context.user_id, note_list, params.task_id)
    output = UnlinkNoteListOutput(
        list_id=note_list.id, list_name=note_list.name, task_id=params.task_id
    )
    return CapabilityResult(output=output.model_dump())


unlink_note_list_capability = Capability(
    name="notes.unlink",
    label="Unlink note list",
    description=(
        "Remove the link between a note list and a task. Applies immediately; not undoable."
    ),
    input_schema=UnlinkNoteListInput,
    output_schema=UnlinkNoteListOutput,
    permission_scope=PermissionScope.write,
    run=_run_unlink,
)


class DeleteNoteInput(BaseModel):
    note_id: str = Field(description="Id of the note to delete.")


class DeleteNoteOutput(BaseModel):
    note_id: str
    title: str


@typed_previewer(DeleteNoteInput)
async def _preview_delete(context: CapabilityContext, params: DeleteNoteInput) -> CapabilityPreview:
    """Name the note on the card, as goals.delete does (#580)."""
    note = await notes_service.get_note(context.db, context.user_id, params.note_id)
    if note is None:
        return CapabilityPreview(
            summary="That note no longer exists, so there is nothing to delete.",
            stage=False,
        )
    return CapabilityPreview(
        summary=f"Delete '{note.title}'? You can undo this.",
        items=[ConfirmationItem(id=note.id, label=note.title)],
    )


@typed_runner(DeleteNoteInput)
async def _run_delete(context: CapabilityContext, params: DeleteNoteInput) -> CapabilityResult:
    note = await notes_service.get_note(context.db, context.user_id, params.note_id)
    if note is None:
        raise ValueError(f"note '{params.note_id}' not found")
    title = note.title
    await notes_service.delete_note(context.db, note)
    output = DeleteNoteOutput(note_id=params.note_id, title=title)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="notes.restore_deleted", params={"note_id": params.note_id}),
    )


delete_note_capability = Capability(
    name="notes.delete",
    label="Delete note",
    description=("Delete a saved note. Destructive: requires confirmation; undoable."),
    input_schema=DeleteNoteInput,
    output_schema=DeleteNoteOutput,
    permission_scope=PermissionScope.destructive,
    preview=_preview_delete,
    run=_run_delete,
)


class RestoreDeletedNoteInput(BaseModel):
    note_id: str = Field(description="Id of the soft-deleted note to restore.")


class RestoreDeletedNoteOutput(BaseModel):
    note_id: str
    title: str


@typed_runner(RestoreDeletedNoteInput)
async def _run_restore_deleted(
    context: CapabilityContext, params: RestoreDeletedNoteInput
) -> CapabilityResult:
    note = await notes_service.restore_note(context.db, context.user_id, params.note_id)
    if note is None:
        raise ValueError(f"note '{params.note_id}' not found or its list is gone")
    output = RestoreDeletedNoteOutput(note_id=note.id, title=note.title)
    return CapabilityResult(output=output.model_dump())


restore_deleted_note_capability = Capability(
    name="notes.restore_deleted",
    description=(
        "Internal: restore a soft-deleted note with its comments. Used only to undo "
        "a delete and never called directly."
    ),
    input_schema=RestoreDeletedNoteInput,
    output_schema=RestoreDeletedNoteOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_deleted,
    hidden=True,
)


class DeleteNoteListInput(BaseModel):
    list_id: str = Field(description="Id of the note list to delete.")


class DeleteNoteListOutput(BaseModel):
    list_id: str
    name: str


@typed_runner(DeleteNoteListInput)
async def _run_delete_list(
    context: CapabilityContext, params: DeleteNoteListInput
) -> CapabilityResult:
    note_list = await notes_service.get_note_list(context.db, context.user_id, params.list_id)
    if note_list is None:
        raise ValueError(f"list '{params.list_id}' not found")
    name = note_list.name
    await notes_service.delete_note_list(context.db, note_list)
    output = DeleteNoteListOutput(list_id=params.list_id, name=name)
    return CapabilityResult(output=output.model_dump())


delete_note_list_capability = Capability(
    name="notes.delete_list",
    label="Delete note list",
    description=(
        "Delete a note list and all its notes. Destructive: requires "
        "confirmation; cannot be undone."
    ),
    input_schema=DeleteNoteListInput,
    output_schema=DeleteNoteListOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_list,
)
