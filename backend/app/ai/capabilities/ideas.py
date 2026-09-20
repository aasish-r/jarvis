"""Capabilities over the ideas domain.

Thin wrappers over `app.domains.ideas.service`; no domain logic lives here. The
search Capability surfaces the `ideas.list` View Component from real idea rows,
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
from app.domains.ideas import service as ideas_service

IDEAS_VIEW_ID = "ideas.list"


class IdeaSummary(BaseModel):
    id: str
    list_id: str
    list_name: str
    title: str
    note: str
    url: str | None = None
    is_favourite: bool


class IdeaListIndexEntry(BaseModel):
    id: str
    name: str
    count: int


class SearchIdeasInput(BaseModel):
    query: str | None = Field(
        default=None,
        description=(
            "What the user is looking for. Matched case-insensitively against "
            "list names, idea titles, and notes."
        ),
    )
    list: str | None = Field(
        default=None, description="Optional list name (or id) to narrow the search to."
    )
    favourites_only: bool = Field(
        default=False, description="When true, return only the user's starred ideas."
    )


class SearchIdeasOutput(BaseModel):
    query: str | None
    list_name: str | None
    matched: bool
    total: int
    lists: list[IdeaListIndexEntry]
    ideas: list[IdeaSummary]


@typed_runner(SearchIdeasInput)
async def _run_search(context: CapabilityContext, params: SearchIdeasInput) -> CapabilityResult:
    idea_lists = await ideas_service.list_idea_lists(context.db, context.user_id)
    counts = Counter(
        idea.list_id for idea in await ideas_service.list_ideas(context.db, context.user_id)
    )
    list_names = {idea_list.id: idea_list.name for idea_list in idea_lists}

    resolved = None
    if params.list:
        resolved = await ideas_service.resolve_idea_list(context.db, context.user_id, params.list)
        ideas = (
            await ideas_service.list_ideas(
                context.db,
                context.user_id,
                list_id=resolved.id,
                favourites_only=params.favourites_only,
                query=params.query,
            )
            if resolved is not None
            else []
        )
    else:
        ideas = await ideas_service.list_ideas(
            context.db,
            context.user_id,
            favourites_only=params.favourites_only,
            query=params.query,
        )

    summaries = [
        IdeaSummary(
            id=idea.id,
            list_id=idea.list_id,
            list_name=list_names.get(idea.list_id, ""),
            title=idea.title,
            note=idea.note,
            url=idea.url,
            is_favourite=idea.is_favourite,
        )
        for idea in ideas
    ]
    output = SearchIdeasOutput(
        query=params.query,
        list_name=resolved.name if resolved is not None else None,
        matched=bool(summaries),
        total=len(summaries),
        lists=[
            IdeaListIndexEntry(
                id=idea_list.id, name=idea_list.name, count=counts.get(idea_list.id, 0)
            )
            for idea_list in idea_lists
        ],
        ideas=summaries,
    )
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=IDEAS_VIEW_ID,
                title=resolved.name if resolved is not None else "Ideas",
                params=payload,
            )
        ],
    )


search_ideas_capability = Capability(
    name="ideas.search",
    description=(
        "Search the user's saved idea lists and ideas, ranked favourites first. "
        "Call this before suggesting or recommending an idea, so the answer comes "
        "from what the user saved. Returns a renderable idea list plus a list "
        "index; 'matched' is false when nothing matched."
    ),
    input_schema=SearchIdeasInput,
    output_schema=SearchIdeasOutput,
    permission_scope=PermissionScope.read,
    run=_run_search,
)


class LinkedTaskRef(BaseModel):
    id: str
    title: str


class IdeaListSummary(BaseModel):
    id: str
    name: str
    description: str
    idea_count: int
    linked_tasks: list[LinkedTaskRef]


class ListIdeaListsInput(BaseModel):
    pass


class ListIdeaListsOutput(BaseModel):
    lists: list[IdeaListSummary]


@typed_runner(ListIdeaListsInput)
async def _run_lists(context: CapabilityContext, params: ListIdeaListsInput) -> CapabilityResult:
    idea_lists = await ideas_service.list_idea_lists(context.db, context.user_id)
    counts = Counter(
        idea.list_id for idea in await ideas_service.list_ideas(context.db, context.user_id)
    )
    summaries = []
    for idea_list in idea_lists:
        linked = await ideas_service.list_linked_tasks(context.db, context.user_id, idea_list.id)
        summaries.append(
            IdeaListSummary(
                id=idea_list.id,
                name=idea_list.name,
                description=idea_list.description,
                idea_count=counts.get(idea_list.id, 0),
                linked_tasks=[LinkedTaskRef(id=task.id, title=task.title) for task in linked],
            )
        )
    output = ListIdeaListsOutput(lists=summaries)
    return CapabilityResult(output=output.model_dump(mode="json"))


list_idea_lists_capability = Capability(
    name="ideas.lists",
    description=(
        "List the user's idea lists with their idea counts and linked tasks. Use "
        "this whenever the user asks what idea lists they have."
    ),
    input_schema=ListIdeaListsInput,
    output_schema=ListIdeaListsOutput,
    permission_scope=PermissionScope.read,
    run=_run_lists,
)


class AddIdeaInput(BaseModel):
    list: str = Field(
        description="Name (or id) of the list to add to; created if it does not exist."
    )
    title: str = Field(description="The idea itself, in the user's words.")
    note: str = Field(default="", description="Optional extra detail.")
    url: str | None = Field(default=None, description="Optional link.")
    favourite: bool = Field(default=False, description="Star the idea for later recall.")


class AddIdeaOutput(BaseModel):
    idea_id: str
    list_id: str
    list_name: str
    title: str
    is_favourite: bool


@typed_runner(AddIdeaInput)
async def _run_add(context: CapabilityContext, params: AddIdeaInput) -> CapabilityResult:
    idea_list = await ideas_service.get_or_create_idea_list(
        context.db, context.user_id, params.list
    )
    idea = await ideas_service.create_idea(
        context.db,
        context.user_id,
        {
            "list_id": idea_list.id,
            "title": params.title,
            "note": params.note,
            "url": params.url,
            "is_favourite": params.favourite,
        },
    )
    output = AddIdeaOutput(
        idea_id=idea.id,
        list_id=idea_list.id,
        list_name=idea_list.name,
        title=idea.title,
        is_favourite=idea.is_favourite,
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="ideas.delete", params={"idea_id": idea.id}),
    )


add_idea_capability = Capability(
    name="ideas.add",
    description=(
        "Save an idea to one of the user's lists, creating the list if needed. "
        "Use this when the user asks to remember or save an idea. The write "
        "applies immediately and can be undone."
    ),
    input_schema=AddIdeaInput,
    output_schema=AddIdeaOutput,
    permission_scope=PermissionScope.write,
    run=_run_add,
)


class CreateIdeaListInput(BaseModel):
    name: str = Field(description="Name of the new idea list.")
    description: str = Field(default="", description="Optional description.")


class CreateIdeaListOutput(BaseModel):
    list_id: str
    name: str


@typed_runner(CreateIdeaListInput)
async def _run_create_list(
    context: CapabilityContext, params: CreateIdeaListInput
) -> CapabilityResult:
    idea_list = await ideas_service.create_idea_list(
        context.db, context.user_id, params.name, params.description
    )
    output = CreateIdeaListOutput(list_id=idea_list.id, name=idea_list.name)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="ideas.delete_list", params={"list_id": idea_list.id}),
    )


create_idea_list_capability = Capability(
    name="ideas.create_list",
    description=(
        "Create a new, empty idea list. Use this when the user asks to start an "
        "idea list. The write applies immediately and can be undone."
    ),
    input_schema=CreateIdeaListInput,
    output_schema=CreateIdeaListOutput,
    permission_scope=PermissionScope.write,
    run=_run_create_list,
)


class LinkIdeaListInput(BaseModel):
    list: str = Field(description="Name (or id) of the idea list to link.")
    task_id: str = Field(description="Id of the task to link; resolve it with tasks.list first.")


class LinkIdeaListOutput(BaseModel):
    list_id: str
    list_name: str
    task_id: str


@typed_runner(LinkIdeaListInput)
async def _run_link(context: CapabilityContext, params: LinkIdeaListInput) -> CapabilityResult:
    idea_list = await ideas_service.resolve_idea_list(context.db, context.user_id, params.list)
    if idea_list is None:
        raise ValueError(f"list '{params.list}' not found")
    await ideas_service.link_task(context.db, context.user_id, idea_list, params.task_id)
    output = LinkIdeaListOutput(
        list_id=idea_list.id, list_name=idea_list.name, task_id=params.task_id
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(
            capability="ideas.unlink", params={"list": idea_list.id, "task_id": params.task_id}
        ),
    )


link_idea_list_capability = Capability(
    name="ideas.link",
    description=(
        "Link an idea list to one of the user's tasks, so the ideas sit next to "
        "the work they belong to. The write applies immediately and can be undone."
    ),
    input_schema=LinkIdeaListInput,
    output_schema=LinkIdeaListOutput,
    permission_scope=PermissionScope.write,
    run=_run_link,
)


class UnlinkIdeaListInput(BaseModel):
    list: str = Field(description="Name (or id) of the idea list to unlink.")
    task_id: str = Field(description="Id of the task to unlink.")


class UnlinkIdeaListOutput(BaseModel):
    list_id: str
    list_name: str
    task_id: str


@typed_runner(UnlinkIdeaListInput)
async def _run_unlink(context: CapabilityContext, params: UnlinkIdeaListInput) -> CapabilityResult:
    idea_list = await ideas_service.resolve_idea_list(context.db, context.user_id, params.list)
    if idea_list is None:
        raise ValueError(f"list '{params.list}' not found")
    await ideas_service.unlink_task(context.db, context.user_id, idea_list, params.task_id)
    output = UnlinkIdeaListOutput(
        list_id=idea_list.id, list_name=idea_list.name, task_id=params.task_id
    )
    return CapabilityResult(output=output.model_dump())


unlink_idea_list_capability = Capability(
    name="ideas.unlink",
    description=(
        "Remove the link between an idea list and a task. Use this to undo a "
        "link. The write applies immediately."
    ),
    input_schema=UnlinkIdeaListInput,
    output_schema=UnlinkIdeaListOutput,
    permission_scope=PermissionScope.write,
    run=_run_unlink,
)


class DeleteIdeaInput(BaseModel):
    idea_id: str = Field(description="Id of the idea to delete.")


class DeleteIdeaOutput(BaseModel):
    idea_id: str
    title: str


@typed_runner(DeleteIdeaInput)
async def _run_delete(context: CapabilityContext, params: DeleteIdeaInput) -> CapabilityResult:
    idea = await ideas_service.get_idea(context.db, context.user_id, params.idea_id)
    if idea is None:
        raise ValueError(f"idea '{params.idea_id}' not found")
    title = idea.title
    await ideas_service.delete_idea(context.db, idea)
    output = DeleteIdeaOutput(idea_id=params.idea_id, title=title)
    return CapabilityResult(output=output.model_dump())


delete_idea_capability = Capability(
    name="ideas.delete",
    description=(
        "Permanently delete a saved idea. This is destructive and cannot be "
        "undone, so it always requires the user's confirmation."
    ),
    input_schema=DeleteIdeaInput,
    output_schema=DeleteIdeaOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete,
)


class DeleteIdeaListInput(BaseModel):
    list_id: str = Field(description="Id of the idea list to delete.")


class DeleteIdeaListOutput(BaseModel):
    list_id: str
    name: str


@typed_runner(DeleteIdeaListInput)
async def _run_delete_list(
    context: CapabilityContext, params: DeleteIdeaListInput
) -> CapabilityResult:
    idea_list = await ideas_service.get_idea_list(context.db, context.user_id, params.list_id)
    if idea_list is None:
        raise ValueError(f"list '{params.list_id}' not found")
    name = idea_list.name
    await ideas_service.delete_idea_list(context.db, idea_list)
    output = DeleteIdeaListOutput(list_id=params.list_id, name=name)
    return CapabilityResult(output=output.model_dump())


delete_idea_list_capability = Capability(
    name="ideas.delete_list",
    description=(
        "Permanently delete an idea list and all the ideas in it. This is "
        "destructive and cannot be undone, so it always requires confirmation."
    ),
    input_schema=DeleteIdeaListInput,
    output_schema=DeleteIdeaListOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_list,
)
