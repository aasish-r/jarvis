"""Read Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here.
"""

from datetime import date

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
    ViewReference,
)
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action


class ListTasksInput(BaseModel):
    status: str | None = Field(
        default=None,
        description=(
            "Optional status filter: 'open' for everything not done, or one of "
            "'confirmed', 'scheduled', 'in_progress', 'done', 'skipped'."
        ),
    )
    priority: int | None = Field(default=None, ge=1, le=5, description="Optional priority 1-5.")


class TaskSummary(BaseModel):
    id: str
    title: str
    status: str
    priority: int
    life_area: str
    due_date: date | None = None
    scheduled_date: date | None = None
    estimated_minutes: int | None = None


class ListTasksOutput(BaseModel):
    tasks: list[TaskSummary]


async def _run(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ListTasksInput)
    tasks = await tasks_service.list_tasks(
        context.db, context.user_id, status=params.status, priority=params.priority
    )
    summaries = [
        TaskSummary(
            id=task.id,
            title=task.title,
            status=task.status,
            priority=task.priority,
            life_area=task.life_area,
            due_date=task.due_date,
            scheduled_date=task.scheduled_date,
            estimated_minutes=task.estimated_minutes,
        )
        for task in tasks
    ]
    output = ListTasksOutput(tasks=summaries)
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id="tasks.list",
                title="Task list",
                params={"tasks": payload["tasks"]},
            )
        ],
    )


list_tasks_capability = Capability(
    name="tasks.list",
    description=(
        "List the user's tasks, optionally filtered by status or priority. "
        "Use this whenever the user asks to see, find, or review their tasks."
    ),
    input_schema=ListTasksInput,
    output_schema=ListTasksOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run,
)


class CreateTaskInput(BaseModel):
    title: str = Field(min_length=1, max_length=500, description="Short task title.")
    description: str | None = Field(default=None, description="Optional longer detail.")
    priority: int | None = Field(default=None, ge=1, le=5, description="Priority 1-5.")
    life_area: str | None = Field(default=None, description="'work' or 'personal'.")
    due_date: date | None = Field(default=None, description="Optional due date.")
    scheduled_date: date | None = Field(default=None, description="Optional scheduled date.")
    estimated_minutes: int | None = Field(default=None, ge=1, description="Optional estimate.")


class CreateTaskOutput(BaseModel):
    task_id: str
    title: str


async def _run_create(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, CreateTaskInput)
    payload = params.model_dump(mode="json", exclude_none=True)
    detail = await apply_task_action(
        context.db,
        context.user_id,
        action="create",
        payload=payload,
        auto_applied=True,
        record_audit=False,
    )
    output = CreateTaskOutput(task_id=detail["task_id"], title=detail["title"])
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="tasks.delete", params={"task_id": detail["task_id"]}),
    )


create_task_capability = Capability(
    name="tasks.create",
    description=(
        "Create a new task. Use this when the user asks to add, capture, or "
        "remember a task. The write applies immediately and can be undone."
    ),
    input_schema=CreateTaskInput,
    output_schema=CreateTaskOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_create,
)


class DeleteTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to delete.")


class DeleteTaskOutput(BaseModel):
    task_id: str
    title: str


async def _run_delete(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, DeleteTaskInput)
    detail = await apply_task_action(
        context.db,
        context.user_id,
        action="delete",
        target_task_id=params.task_id,
        auto_applied=True,
        record_audit=False,
    )
    output = DeleteTaskOutput(task_id=detail["task_id"], title=detail["title"])
    return CapabilityResult(output=output.model_dump())


delete_task_capability = Capability(
    name="tasks.delete",
    description=(
        "Permanently delete a task. This is destructive and cannot be undone, "
        "so it always requires the user's confirmation."
    ),
    input_schema=DeleteTaskInput,
    output_schema=DeleteTaskOutput,
    permission_scope=PermissionScope.destructive,
    model_tier=ModelTier.fast,
    run=_run_delete,
)
