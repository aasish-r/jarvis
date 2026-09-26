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
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.domains.notes import service as notes_service

NOTES_VIEW_ID = "notes.list"


class NoteSummary(BaseModel):
    id: str
    list_id: str
    list_name: str
    title: str
    body: str
    url: str | None = None
    is_favourite: bool
    tags: list[str] = Field(default_factory=list)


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
        description=(
            "What the user is looking for. Matched case-insensitively against "
            "list names, note titles, bodies, and tags."
        ),
    )
    favourites_only: bool = Field(
        default=False, description="When true, return only the user's starred notes."
    )
    tags: list[str] | None = Field(
        default=None,
        description=(
            "Optional free-form tags to narrow by. A note must carry every tag "
            "given (matched case-insensitively)."
        ),
    )
    list: str | None = Field(
        default=None, description="Optional list name (or id) to narrow the search to."
    )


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
            ViewReference(
                component_id=NOTES_VIEW_ID,
                title=resolved.name if resolved is not None else "Notes",
                params=payload,
            )
        ],
    )


search_notes_capability = Capability(
    name="notes.search",
    description=(
        "Search the user's saved note lists and notes, ranked favourites first. "
        "Call this before suggesting or recommending a note, so the answer comes "
        "from what the user saved. Returns a renderable note list plus a list "
        "index and a tag index; 'matched' is false when nothing matched."
    ),
    input_schema=SearchNotesInput,
    output_schema=SearchNotesOutput,
    permission_scope=PermissionScope.read,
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
    description=(
        "List the user's note lists with their note counts and linked tasks. Use "
        "this whenever the user asks what note lists they have."
    ),
    input_schema=ListNoteListsInput,
    output_schema=ListNoteListsOutput,
    permission_scope=PermissionScope.read,
    run=_run_lists,
)


class AddNoteInput(BaseModel):
    title: str = Field(description="The note itself, in the user's words.")
    body: str = Field(default="", description="Optional extra detail.")
    url: str | None = Field(default=None, description="Optional link.")
    favourite: bool = Field(default=False, description="Star the note for later recall.")
    tags: list[str] = Field(
        default_factory=list,
        description=(
            "Optional free-form tags, e.g. 'tried', 'good'. Reuse existing tags when they fit."
        ),
    )
    list: str = Field(
        description="Name (or id) of the list to add to; created if it does not exist."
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
    description=(
        "Save a note to one of the user's lists, creating the list if needed. "
        "Use this when the user asks to remember or save a note. The write "
        "applies immediately and can be undone."
    ),
    input_schema=AddNoteInput,
    output_schema=AddNoteOutput,
    permission_scope=PermissionScope.write,
    run=_run_add,
)


class TagNoteInput(BaseModel):
    note_id: str = Field(description="Id of the note to tag; resolve it with notes.search first.")
    add_tags: list[str] | None = Field(
        default=None,
        description=(
            "Tags to add, e.g. 'tried', 'good'. Matched case-insensitively, so "
            "an existing tag is reused rather than duplicated."
        ),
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
    description=(
        "Add and/or remove tags on an existing note, reusing an existing tag when "
        "the intent matches. Use this to record how a saved note turned out, e.g. "
        "'that recipe was great'. The write applies immediately and can be undone."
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
    description=(
        "Create a new, empty note list. Use this when the user asks to start a "
        "note list. The write applies immediately and can be undone."
    ),
    input_schema=CreateNoteListInput,
    output_schema=CreateNoteListOutput,
    permission_scope=PermissionScope.write,
    run=_run_create_list,
)


class LinkNoteListInput(BaseModel):
    list: str = Field(description="Name (or id) of the note list to link.")
    task_id: str = Field(description="Id of the task to link; resolve it with tasks.list first.")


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
    description=(
        "Link a note list to one of the user's tasks, so the notes sit next to "
        "the work they belong to. The write applies immediately and can be undone."
    ),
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
    description=(
        "Remove the link between a note list and a task. Use this to undo a "
        "link. The write applies immediately."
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


@typed_runner(DeleteNoteInput)
async def _run_delete(context: CapabilityContext, params: DeleteNoteInput) -> CapabilityResult:
    note = await notes_service.get_note(context.db, context.user_id, params.note_id)
    if note is None:
        raise ValueError(f"note '{params.note_id}' not found")
    title = note.title
    await notes_service.delete_note(context.db, note)
    output = DeleteNoteOutput(note_id=params.note_id, title=title)
    return CapabilityResult(output=output.model_dump())


delete_note_capability = Capability(
    name="notes.delete",
    description=(
        "Permanently delete a saved note. This is destructive and cannot be "
        "undone, so it always requires the user's confirmation."
    ),
    input_schema=DeleteNoteInput,
    output_schema=DeleteNoteOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete,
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
    description=(
        "Permanently delete a note list and all the notes in it. This is "
        "destructive and cannot be undone, so it always requires confirmation."
    ),
    input_schema=DeleteNoteListInput,
    output_schema=DeleteNoteListOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_list,
)
