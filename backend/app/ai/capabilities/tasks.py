"""Task Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here. The
read capability renders list/board/backlog/today View Components, and every write
capability returns an `UndoSpec` pointing at the hidden `tasks.restore` capability
so the Conversation can offer a one-click undo (ADR-0001, ADR-0002).
"""

from datetime import date, datetime, time
from typing import Literal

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
from app.core.time import today as today_helper
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action

TaskView = Literal["list", "board", "backlog", "today"]


class TaskSummary(BaseModel):
    id: str
    title: str
    status: str
    priority: int
    life_area: str
    due_date: date | None = None
    scheduled_date: date | None = None
    estimated_minutes: int | None = None


class TaskMutationOutput(TaskSummary):
    """A task write's result: the summary plus the id the model should act on."""

    task_id: str


def _summarize_task(task) -> TaskSummary:
    return TaskSummary(
        id=task.id,
        title=task.title,
        status=task.status,
        priority=task.priority,
        life_area=task.life_area,
        due_date=task.due_date,
        scheduled_date=task.scheduled_date,
        estimated_minutes=task.estimated_minutes,
    )


def _task_payloads(tasks) -> list[dict]:
    return [_summarize_task(task).model_dump(mode="json") for task in tasks]


def _task_output(task) -> dict:
    summary = _summarize_task(task)
    return TaskMutationOutput(task_id=summary.id, **summary.model_dump()).model_dump(mode="json")


async def _load_task(context: CapabilityContext, task_id: str):
    task = await tasks_service.get_task(context.db, context.user_id, task_id)
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


# --- tasks.list: one read capability, four task views -----------------------


class ListTasksInput(BaseModel):
    status: str | None = Field(
        default=None,
        description=(
            "Optional status filter: 'open' for everything not done, or one of "
            "'confirmed', 'scheduled', 'in_progress', 'done', 'skipped'."
        ),
    )
    priority: int | None = Field(default=None, ge=1, le=5, description="Optional priority 1-5.")
    view: TaskView = Field(
        default="list",
        description=(
            "Which task view to render: 'list' (flat list), 'board' (status "
            "columns), 'backlog' (unscheduled/overdue work), or 'today'."
        ),
    )


class ListTasksOutput(BaseModel):
    view: str
    tasks: list[TaskSummary]
    board: dict[str, list[TaskSummary]] | None = None


@typed_runner(ListTasksInput)
async def _run_list(context: CapabilityContext, params: ListTasksInput) -> CapabilityResult:
    if params.view == "board":
        buckets = await tasks_service.list_board_tasks(context.db, context.user_id)
        board = {
            name: [_summarize_task(task) for task in bucket] for name, bucket in buckets.items()
        }
        flat = [task for bucket in board.values() for task in bucket]
        output = ListTasksOutput(view="board", tasks=flat, board=board)
        view = ViewReference(
            component_id="tasks.board",
            title="Task board",
            params={
                "board": {
                    name: [task.model_dump(mode="json") for task in bucket]
                    for name, bucket in board.items()
                }
            },
        )
    elif params.view == "backlog":
        tasks = await tasks_service.list_backlog(context.db, context.user_id)
        output = ListTasksOutput(view="backlog", tasks=[_summarize_task(t) for t in tasks])
        view = ViewReference(
            component_id="tasks.backlog",
            title="Task backlog",
            params={"tasks": _task_payloads(tasks)},
        )
    elif params.view == "today":
        today_d = await today_helper(context.db, context.user_id)
        week = await tasks_service.list_tasks_for_week(context.db, context.user_id, today_d)
        tasks = [task for task in week if task.scheduled_date == today_d]
        output = ListTasksOutput(view="today", tasks=[_summarize_task(t) for t in tasks])
        view = ViewReference(
            component_id="tasks.today",
            title="Today's tasks",
            params={"date": today_d.isoformat(), "tasks": _task_payloads(tasks)},
        )
    else:
        tasks = await tasks_service.list_tasks(
            context.db, context.user_id, status=params.status, priority=params.priority
        )
        output = ListTasksOutput(view="list", tasks=[_summarize_task(t) for t in tasks])
        view = ViewReference(
            component_id="tasks.list",
            title="Task list",
            params={"tasks": _task_payloads(tasks)},
        )
    return CapabilityResult(output=output.model_dump(mode="json"), views=[view])


list_tasks_capability = Capability(
    name="tasks.list",
    description=(
        "List the user's tasks, optionally filtered by status or priority, and "
        "render them as a list, board, backlog, or today view. Use this whenever "
        "the user asks to see, find, or review their tasks, and before acting on "
        "a task the user referred to by description rather than id."
    ),
    input_schema=ListTasksInput,
    output_schema=ListTasksOutput,
    permission_scope=PermissionScope.read,
    run=_run_list,
)


# --- Write capabilities -----------------------------------------------------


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


@typed_runner(CreateTaskInput)
async def _run_create(context: CapabilityContext, params: CreateTaskInput) -> CapabilityResult:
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
    run=_run_create,
)


class DeleteTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to delete.")


class DeleteTaskOutput(BaseModel):
    task_id: str
    title: str


@typed_runner(DeleteTaskInput)
async def _run_delete(context: CapabilityContext, params: DeleteTaskInput) -> CapabilityResult:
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
    run=_run_delete,
)


# The fields a write can restore. `tasks.restore` is the shared inverse every
# write points at, so each capability only has to snapshot the fields it touched.
_RESTORABLE_FIELDS = (
    "title",
    "description",
    "priority",
    "life_area",
    "due_date",
    "estimated_minutes",
    "status",
    "scheduled_date",
    "scheduled_time",
    "sort_rank",
    "deferred_count",
    "completed_at",
)


def _jsonable(value):
    if isinstance(value, date | time | datetime):
        return value.isoformat()
    return value


def _snapshot(task, fields) -> dict:
    params: dict = {"task_id": task.id}
    for field in fields:
        params[field] = _jsonable(getattr(task, field))
    return params


class UpdateTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to update.")
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    life_area: str | None = Field(default=None, description="'work' or 'personal'.")
    due_date: date | None = None
    estimated_minutes: int | None = Field(default=None, ge=1)


@typed_runner(UpdateTaskInput)
async def _run_update(context: CapabilityContext, params: UpdateTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    changed = params.model_fields_set - {"task_id"}
    undo_fields = tuple(field for field in _RESTORABLE_FIELDS if field in changed)
    if "priority" in changed:
        undo_fields += ("sort_rank",)
    undo = _snapshot(task, undo_fields)
    data = params.model_dump(exclude_unset=True, exclude={"task_id"})
    await tasks_service.update_task(context.db, task, data)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


update_task_capability = Capability(
    name="tasks.update",
    description=(
        "Update a task's title, description, priority, life area, due date, or "
        "estimate. Apps immediately and can be undone."
    ),
    input_schema=UpdateTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_update,
)


class RescheduleTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to reschedule.")
    scheduled_date: date = Field(description="The new date to schedule the task for.")
    scheduled_time: time | None = Field(default=None, description="Optional time of day.")


@typed_runner(RescheduleTaskInput)
async def _run_reschedule(
    context: CapabilityContext, params: RescheduleTaskInput
) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("status", "scheduled_date", "scheduled_time"))
    await tasks_service.schedule_task(
        context.db, task, params.scheduled_date, params.scheduled_time
    )
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


reschedule_task_capability = Capability(
    name="tasks.reschedule",
    description=(
        "Reschedule a task to a specific date (and optional time). Apps "
        "immediately and can be undone."
    ),
    input_schema=RescheduleTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_reschedule,
)


class CompleteTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to mark complete.")


@typed_runner(CompleteTaskInput)
async def _run_complete(context: CapabilityContext, params: CompleteTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("status", "completed_at"))
    await tasks_service.complete_task(context.db, task)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


complete_task_capability = Capability(
    name="tasks.complete",
    description=("Mark a task complete. Apps immediately and can be undone."),
    input_schema=CompleteTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_complete,
)


class SkipTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to skip.")
    reason: str | None = Field(default=None, description="Optional reason for skipping.")


@typed_runner(SkipTaskInput)
async def _run_skip(context: CapabilityContext, params: SkipTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("status",))
    await tasks_service.skip_task(context.db, task, reason=params.reason)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


skip_task_capability = Capability(
    name="tasks.skip",
    description=("Skip a task without completing it. Apps immediately and can be undone."),
    input_schema=SkipTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_skip,
)


class StartTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to start.")


@typed_runner(StartTaskInput)
async def _run_start(context: CapabilityContext, params: StartTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("status",))
    await tasks_service.start_task(context.db, task)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


start_task_capability = Capability(
    name="tasks.start",
    description=(
        "Start working on a task by moving it to in progress. Apps immediately and can be undone."
    ),
    input_schema=StartTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_start,
)


class DeferTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to defer.")
    new_date: date | None = Field(
        default=None,
        description="The date to defer to. Omit to push the task back to the backlog.",
    )
    reason: str | None = Field(default=None, description="Optional reason for deferring.")


@typed_runner(DeferTaskInput)
async def _run_defer(context: CapabilityContext, params: DeferTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("status", "scheduled_date", "scheduled_time", "deferred_count"))
    await tasks_service.defer_task(context.db, task, new_date=params.new_date, reason=params.reason)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


defer_task_capability = Capability(
    name="tasks.defer",
    description=(
        "Defer a task to a later date, or back to the backlog when no date is "
        "given. Apps immediately and can be undone."
    ),
    input_schema=DeferTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_defer,
)


class ReorderTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to move.")
    before_task_id: str | None = Field(
        default=None, description="Move the task immediately before this task."
    )
    after_task_id: str | None = Field(
        default=None, description="Move the task immediately after this task."
    )


@typed_runner(ReorderTaskInput)
async def _run_reorder(context: CapabilityContext, params: ReorderTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    undo = _snapshot(task, ("priority", "sort_rank"))
    await tasks_service.reorder_task(context.db, task, params.before_task_id, params.after_task_id)
    return CapabilityResult(output=_task_output(task), undo=UndoSpec("tasks.restore", undo))


reorder_task_capability = Capability(
    name="tasks.reorder",
    description=(
        "Reorder a task relative to another task, moving it before or after "
        "that task. Provide exactly one of before_task_id or after_task_id. "
        "Apps immediately and can be undone."
    ),
    input_schema=ReorderTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_reorder,
)


class RestoreTaskInput(BaseModel):
    """Internal inverse: put a task back into a previously captured state.

    Not offered to the model (``hidden``); only referenced by the UndoSpec of a
    write capability, so the Conversation's undo route can reverse it.
    """

    task_id: str
    title: str | None = None
    description: str | None = None
    priority: int | None = None
    life_area: str | None = None
    due_date: date | None = None
    estimated_minutes: int | None = None
    status: str | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    sort_rank: int | None = None
    deferred_count: int | None = None
    completed_at: datetime | None = None


@typed_runner(RestoreTaskInput)
async def _run_restore(context: CapabilityContext, params: RestoreTaskInput) -> CapabilityResult:
    task = await _load_task(context, params.task_id)
    data = params.model_dump(exclude_unset=True, exclude={"task_id"})
    for key, value in data.items():
        setattr(task, key, value)
    await context.db.flush()
    await context.db.refresh(task)
    return CapabilityResult(output=_task_output(task))


restore_task_capability = Capability(
    name="tasks.restore",
    description=(
        "Internal: restore a task to a previously captured state. Used only to "
        "undo a write and never called directly."
    ),
    input_schema=RestoreTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore,
    hidden=True,
)
