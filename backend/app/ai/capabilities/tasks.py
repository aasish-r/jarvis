"""Task Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here. The
read capability renders list/board/backlog/today View Components, and every write
capability returns an `UndoSpec` pointing at the hidden `tasks.restore` capability
so the Conversation can offer a one-click undo (ADR-0001, ADR-0002).
"""

from datetime import date, time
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
from app.ai.serialization import restorable_fields, restore_input_model, snapshot
from app.core.time import today as today_helper
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import LifeArea, TaskFilter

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
    life_area: LifeArea | None = Field(
        default=None, description="Only tasks in 'work' or 'personal'."
    )
    goal_id: str | None = Field(default=None, description="Only tasks linked to this goal id.")
    due_after: date | None = Field(
        default=None, description="Only tasks due on or after this date (inclusive)."
    )
    due_before: date | None = Field(
        default=None, description="Only tasks due before this date (exclusive)."
    )
    unscheduled: bool | None = Field(default=None, description="Only tasks with no scheduled date.")
    query: str | None = Field(
        default=None,
        description="Free text matched case-insensitively against task title and description.",
    )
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
    narrowing = TaskFilter(
        priority=params.priority,
        life_area=params.life_area,
        goal_id=params.goal_id,
        due_after=params.due_after,
        due_before=params.due_before,
        unscheduled=params.unscheduled,
        query=params.query,
    )
    if params.view == "board":
        buckets = await tasks_service.list_board_tasks(
            context.db, context.user_id, filters=narrowing
        )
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
        tasks = await tasks_service.list_backlog(context.db, context.user_id, filters=narrowing)
        output = ListTasksOutput(view="backlog", tasks=[_summarize_task(t) for t in tasks])
        view = ViewReference(
            component_id="tasks.backlog",
            title="Task backlog",
            params={"tasks": _task_payloads(tasks)},
        )
    elif params.view == "today":
        today_d = await today_helper(context.db, context.user_id)
        week = await tasks_service.list_tasks_for_week(
            context.db, context.user_id, today_d, filters=narrowing
        )
        tasks = [task for task in week if task.scheduled_date == today_d]
        output = ListTasksOutput(view="today", tasks=[_summarize_task(t) for t in tasks])
        view = ViewReference(
            component_id="tasks.today",
            title="Today's tasks",
            params={"date": today_d.isoformat(), "tasks": _task_payloads(tasks)},
        )
    else:
        tasks = await tasks_service.list_tasks(
            context.db,
            context.user_id,
            filters=narrowing.model_copy(update={"status": params.status}),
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
        "List the user's tasks, optionally narrowed by status, priority, life "
        "area, goal, due window, scheduled state, or free text, and render them "
        "as a list, board, backlog, or today view. Use this whenever the user "
        "asks to see, find, or review their tasks, and before acting on a task "
        "the user referred to by description rather than id."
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
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec("tasks.restore_deleted", {"task_ids": [params.task_id]}),
    )


delete_task_capability = Capability(
    name="tasks.delete",
    description=(
        "Delete a task. This is destructive, so it always requires the user's "
        "confirmation, but it can be undone."
    ),
    input_schema=DeleteTaskInput,
    output_schema=DeleteTaskOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete,
)


class RestoreDeletedTasksInput(BaseModel):
    task_ids: list[str] = Field(
        default_factory=list, description="Ids of the soft-deleted tasks to restore."
    )


class RestoreDeletedTasksOutput(BaseModel):
    task_ids: list[str]


@typed_runner(RestoreDeletedTasksInput)
async def _run_restore_deleted(
    context: CapabilityContext, params: RestoreDeletedTasksInput
) -> CapabilityResult:
    tasks = await tasks_service.restore_deleted_tasks(context.db, context.user_id, params.task_ids)
    output = RestoreDeletedTasksOutput(task_ids=[task.id for task in tasks])
    return CapabilityResult(output=output.model_dump(mode="json"))


restore_deleted_tasks_capability = Capability(
    name="tasks.restore_deleted",
    description=(
        "Internal: restore soft-deleted tasks by id. Used only to undo a delete "
        "and never called directly."
    ),
    input_schema=RestoreDeletedTasksInput,
    output_schema=RestoreDeletedTasksOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_deleted,
    hidden=True,
)


# The task columns a write cannot restore, declared once. The restorable set is
# derived from the model, so a new column is restored without editing a tuple.
_TASK_NON_RESTORABLE = frozenset(
    {
        "reference_number",
        "source_id",
        "goal_id",
        "ai_reasoning",
        "effort_level",
        "effort_category",
    }
)
_TASK_RESTORABLE = restorable_fields(Task, _TASK_NON_RESTORABLE)


def _task_undo(task, touched: set[str]) -> dict:
    """Snapshot the restorable fields this write touched."""
    params = snapshot(task, exclude=set(_TASK_RESTORABLE) - touched)
    params["task_id"] = task.id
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
    changed = set(params.model_fields_set) - {"task_id"}
    if "priority" in changed:
        changed.add("sort_rank")
    undo = _task_undo(task, changed)
    data = params.model_dump(exclude_unset=True, exclude={"task_id"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="update",
        target_task_id=params.task_id,
        payload=data,
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"status", "scheduled_date", "scheduled_time"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="schedule",
        target_task_id=params.task_id,
        payload={
            "schedule_date": params.scheduled_date,
            "schedule_time": params.scheduled_time,
        },
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"status", "completed_at"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="complete",
        target_task_id=params.task_id,
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"status"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="skip",
        target_task_id=params.task_id,
        payload={"skip_reason": params.reason},
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"status"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="start",
        target_task_id=params.task_id,
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"status", "scheduled_date", "scheduled_time", "deferred_count"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="defer",
        target_task_id=params.task_id,
        payload={"defer_until": params.new_date, "defer_reason": params.reason},
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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
    undo = _task_undo(task, {"priority", "sort_rank"})
    await apply_task_action(
        context.db,
        context.user_id,
        action="reorder",
        target_task_id=params.task_id,
        payload={
            "before_task_id": params.before_task_id,
            "after_task_id": params.after_task_id,
        },
        record_audit=False,
    )
    updated = await _load_task(context, params.task_id)
    return CapabilityResult(output=_task_output(updated), undo=UndoSpec("tasks.restore", undo))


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


# Internal inverse: put a task back into a previously captured state. Not
# offered to the model (hidden); only referenced by a write's UndoSpec.
RestoreTaskInput = restore_input_model(
    Task,
    id_field="task_id",
    name="RestoreTaskInput",
    exclude=_TASK_NON_RESTORABLE,
)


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
