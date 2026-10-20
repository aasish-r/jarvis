"""Task Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here. The
read capability renders list/board/backlog/today View Components, and every write
capability returns an `UndoSpec` pointing at the hidden `tasks.restore` capability
so the Conversation can offer a one-click undo (ADR-0001, ADR-0002).
"""

import logging
from datetime import date, time
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityPreview,
    CapabilityResult,
    ConfirmationItem,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_previewer,
    typed_runner,
)
from app.ai.serialization import restorable_fields, restore_input_model, snapshot
from app.core.time import today as today_helper
from app.domains.coaching import commitments as commitments_service
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import LifeArea, TaskFilter

logger = logging.getLogger(__name__)

TaskView = Literal["list", "board", "backlog", "today"]


async def _capture_promise_for_scheduled_task(
    context: CapabilityContext, *, task_id: str, title: str, scheduled_date: date | None
) -> None:
    """A task scheduled for a date is a promise; capture it as a side effect."""
    if scheduled_date is None:
        return
    try:
        await commitments_service.capture_from_task(
            context.db,
            context.user_id,
            task_id=task_id,
            what=title,
            due_at=scheduled_date,
            source_message_id=context.message_id,
        )
    except Exception:
        logger.exception("Could not capture commitment for task=%s", task_id)


async def _resolve_promises_for_task(context: CapabilityContext, task_id: str) -> None:
    """Completing a linked task keeps its promise (the one resolver rule)."""
    try:
        await commitments_service.resolve_from_ref(
            context.db, context.user_id, ref_type="task", ref_id=task_id
        )
    except Exception:
        logger.exception("Could not resolve commitment for task=%s", task_id)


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
    created_after: date | None = Field(
        default=None, description="Only tasks created on or after this date (inclusive)."
    )
    created_before: date | None = Field(
        default=None, description="Only tasks created before this date (exclusive)."
    )
    scheduled_after: date | None = Field(
        default=None, description="Only tasks scheduled on or after this date (inclusive)."
    )
    scheduled_before: date | None = Field(
        default=None, description="Only tasks scheduled before this date (exclusive)."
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
        created_after=params.created_after,
        created_before=params.created_before,
        scheduled_after=params.scheduled_after,
        scheduled_before=params.scheduled_before,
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
    await _capture_promise_for_scheduled_task(
        context,
        task_id=detail["task_id"],
        title=detail["title"],
        scheduled_date=params.scheduled_date,
    )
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


@typed_previewer(DeleteTaskInput)
async def _preview_delete(context: CapabilityContext, params: DeleteTaskInput) -> CapabilityPreview:
    task = await tasks_service.get_task(context.db, context.user_id, params.task_id)
    if task is None:
        # The task is already gone: report it rather than staging a confirmation
        # for a delete that would no-op.
        return CapabilityPreview(
            summary="That task no longer exists, so there is nothing to delete.",
            stage=False,
        )
    return CapabilityPreview(
        summary=f"Delete '{task.title}'",
        items=[ConfirmationItem(id=task.id, label=task.title)],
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
    preview=_preview_delete,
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
    await _capture_promise_for_scheduled_task(
        context,
        task_id=updated.id,
        title=updated.title,
        scheduled_date=params.scheduled_date,
    )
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
    await _resolve_promises_for_task(context, params.task_id)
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
    task = await tasks_service.restore_task(context.db, task, data)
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


# --- Bulk Capabilities over the shared Task Filter ---------------------------
#
# Each bulk verb accepts the same TaskFilter the reads consume (a view selection
# arrives as ``ids``; a sentence arrives as criteria), resolves the matching ids
# server-side, and writes one UndoSpec covering the batch. Delete is destructive
# and stages one confirmation carrying the count and readable criteria; the rest
# auto-apply. The Capability layer owns only the filter and the snapshot — all
# per-task lifecycle rules stay in the tasks domain service.


class BulkMutationOutput(BaseModel):
    matched: int
    task_ids: list[str]


def _describe_task_filter(filters: TaskFilter) -> str:
    """A short, readable rendering of a Task Filter for a confirmation card."""
    parts: list[str] = []
    if filters.ids:
        parts.append("selected")
    if filters.status == "open":
        parts.append("open")
    elif filters.status:
        parts.append(filters.status.replace("_", " "))
    if filters.priority is not None:
        parts.append(f"priority-{filters.priority}")
    if filters.life_area:
        parts.append(filters.life_area)
    if filters.goal_id:
        parts.append("goal-linked")
    if filters.unscheduled:
        parts.append("unscheduled")
    if filters.due_after is not None and filters.due_before is not None:
        parts.append(f"due {filters.due_after.isoformat()} to {filters.due_before.isoformat()}")
    elif filters.due_after is not None:
        parts.append(f"due on/after {filters.due_after.isoformat()}")
    elif filters.due_before is not None:
        parts.append(f"due before {filters.due_before.isoformat()}")
    if filters.created_after is not None and filters.created_before is not None:
        parts.append(
            f"created {filters.created_after.isoformat()} to {filters.created_before.isoformat()}"
        )
    elif filters.created_after is not None:
        parts.append(f"created on/after {filters.created_after.isoformat()}")
    elif filters.created_before is not None:
        parts.append(f"created before {filters.created_before.isoformat()}")
    if filters.scheduled_after is not None and filters.scheduled_before is not None:
        parts.append(
            f"scheduled {filters.scheduled_after.isoformat()} to "
            f"{filters.scheduled_before.isoformat()}"
        )
    elif filters.scheduled_after is not None:
        parts.append(f"scheduled on/after {filters.scheduled_after.isoformat()}")
    elif filters.scheduled_before is not None:
        parts.append(f"scheduled before {filters.scheduled_before.isoformat()}")
    if filters.query:
        parts.append(f"matching '{filters.query}'")
    return " ".join(parts)


def _bulk_summary(verb: str, filters: TaskFilter, count: int | None = None) -> str:
    criteria = _describe_task_filter(filters)
    if count is None:
        return f"{verb} tasks matching {criteria}" if criteria else f"{verb} all matching tasks"
    if criteria:
        return f"{verb} {count} {criteria} tasks"
    return f"{verb} {count} tasks"


def _summarize_bulk(verb: str):
    def summarize(filters: TaskFilter) -> str:
        return _bulk_summary(verb, filters)

    return summarize


def _bulk_output(tasks) -> BulkMutationOutput:
    return BulkMutationOutput(matched=len(tasks), task_ids=[task.id for task in tasks])


# --- Bulk delete (destructive) ----------------------------------------------


class BulkDeleteInput(TaskFilter):
    """Delete every task matching the filter, as one staged action."""


@typed_runner(BulkDeleteInput)
async def _run_bulk_delete(context: CapabilityContext, params: BulkDeleteInput) -> CapabilityResult:
    tasks = await tasks_service.list_matching_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    await tasks_service.delete_tasks(context.db, tasks)
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_deleted", {"task_ids": output.task_ids}),
    )


@typed_previewer(BulkDeleteInput)
async def _preview_bulk_delete(
    context: CapabilityContext, params: BulkDeleteInput
) -> CapabilityPreview:
    tasks = await tasks_service.list_matching_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityPreview(
            summary="No tasks match that filter, so there is nothing to delete.",
            stage=False,
        )
    return CapabilityPreview(
        summary=_bulk_summary("Delete", params, len(tasks)),
        items=[ConfirmationItem(id=task.id, label=task.title) for task in tasks],
    )


bulk_delete_capability = Capability(
    name="tasks.bulk_delete",
    description=(
        "Delete every task matching a filter in one action. Use this to clear a "
        "set ('clear the backlog', 'delete everything due before Friday'). This "
        "is destructive, so it always requires the user's confirmation and can "
        "be undone."
    ),
    input_schema=BulkDeleteInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_bulk_delete,
    preview=_preview_bulk_delete,
    summarize=_summarize_bulk("Delete"),
)


# --- Bulk complete -----------------------------------------------------------


class BulkCompleteInput(TaskFilter):
    """Mark every task matching the filter complete."""


@typed_runner(BulkCompleteInput)
async def _run_bulk_complete(
    context: CapabilityContext, params: BulkCompleteInput
) -> CapabilityResult:
    tasks = await tasks_service.list_matching_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [_task_undo(task, {"status", "completed_at"}) for task in tasks]
    await tasks_service.complete_tasks(context.db, tasks)
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_complete_capability = Capability(
    name="tasks.bulk_complete",
    description=(
        "Mark every task matching a filter complete in one action ('mark "
        "everything from today done'). Apps immediately and can be undone as a "
        "batch."
    ),
    input_schema=BulkCompleteInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_bulk_complete,
    summarize=_summarize_bulk("Complete"),
)


# --- Bulk update -------------------------------------------------------------


# The explicit update targets, keyed by the input field the View Component
# sends and valued by the task column it sets. Every remaining TaskFilter field
# is a pure match predicate, so setting a field never also filters on it.
_BULK_UPDATE_TARGETS = {
    "set_title": "title",
    "set_description": "description",
    "set_priority": "priority",
    "set_life_area": "life_area",
    "set_due_date": "due_date",
    "set_estimated_minutes": "estimated_minutes",
}


class BulkUpdateInput(TaskFilter):
    """Apply the same field changes to every task matching the filter.

    The View Component sends the selection as ``ids`` and the new values under
    explicit ``set_*`` names (``{"ids": [...], "set_priority": 1}``). The
    inherited ``TaskFilter`` fields — including ``priority`` and ``life_area`` —
    stay pure match predicates, so "set every priority-1 task to personal"
    matches priority 1 rather than the value being written.
    """

    set_title: str | None = Field(default=None, min_length=1, max_length=500)
    set_description: str | None = None
    set_priority: int | None = Field(default=None, ge=1, le=5)
    set_life_area: LifeArea | None = None
    set_due_date: date | None = None
    set_estimated_minutes: int | None = Field(default=None, ge=1)
    clear_fields: list[Literal["description", "due_date", "estimated_minutes"]] | None = Field(
        default=None, description="Fields to clear on every match."
    )


def _bulk_update_filter(params: BulkUpdateInput) -> TaskFilter:
    """The match predicate for a bulk update: the inherited TaskFilter fields."""
    return TaskFilter(**params.model_dump(include=set(TaskFilter.model_fields)))


def _summarize_bulk_update(params: BulkUpdateInput) -> str:
    return _bulk_summary("Update", _bulk_update_filter(params))


@typed_runner(BulkUpdateInput)
async def _run_bulk_update(context: CapabilityContext, params: BulkUpdateInput) -> CapabilityResult:
    tasks = await tasks_service.list_matching_tasks(
        context.db, context.user_id, _bulk_update_filter(params)
    )
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    changed: set[str] = set()
    data: dict = {}
    for source, target in _BULK_UPDATE_TARGETS.items():
        if source in params.model_fields_set:
            data[target] = getattr(params, source)
            changed.add(target)
    for field in params.clear_fields or []:
        data[field] = None
        changed.add(field)
    if not data:
        raise ValueError("bulk_update requires at least one field to change")
    if "priority" in changed:
        # A priority change re-ranks the task within its new band.
        changed.add("sort_rank")
    snapshots = [_task_undo(task, changed) for task in tasks]
    await tasks_service.update_tasks(context.db, tasks, data)
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_update_capability = Capability(
    name="tasks.bulk_update",
    description=(
        "Update every task matching a filter at once: set priority, life area, "
        "due date, title, description, or estimate, or clear a nullable field. "
        "Apps immediately and can be undone as a batch."
    ),
    input_schema=BulkUpdateInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_bulk_update,
    summarize=_summarize_bulk_update,
)


# --- Bulk reschedule ---------------------------------------------------------


class BulkRescheduleInput(TaskFilter):
    """Schedule every task matching the filter for one date."""

    scheduled_date: date = Field(description="The new date to schedule every match for.")
    scheduled_time: time | None = Field(default=None, description="Optional time of day.")


@typed_runner(BulkRescheduleInput)
async def _run_bulk_reschedule(
    context: CapabilityContext, params: BulkRescheduleInput
) -> CapabilityResult:
    tasks = await tasks_service.list_matching_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [_task_undo(task, {"status", "scheduled_date", "scheduled_time"}) for task in tasks]
    await tasks_service.reschedule_tasks(
        context.db, tasks, params.scheduled_date, params.scheduled_time
    )
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_reschedule_capability = Capability(
    name="tasks.bulk_reschedule",
    description=(
        "Reschedule every task matching a filter to one date and optional time. "
        "Apps immediately and can be undone as a batch."
    ),
    input_schema=BulkRescheduleInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_bulk_reschedule,
    summarize=_summarize_bulk("Reschedule"),
)


# --- Bulk defer --------------------------------------------------------------


class BulkDeferInput(TaskFilter):
    """Defer every task matching the filter, optionally to a new date."""

    new_date: date | None = Field(
        default=None,
        description="The date to defer every match to. Omit to push them back to the backlog.",
    )
    reason: str | None = Field(default=None, description="Optional reason for deferring.")


@typed_runner(BulkDeferInput)
async def _run_bulk_defer(context: CapabilityContext, params: BulkDeferInput) -> CapabilityResult:
    tasks = await tasks_service.list_matching_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [
        _task_undo(task, {"status", "scheduled_date", "scheduled_time", "deferred_count"})
        for task in tasks
    ]
    await tasks_service.defer_tasks(
        context.db, tasks, new_date=params.new_date, reason=params.reason
    )
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_defer_capability = Capability(
    name="tasks.bulk_defer",
    description=(
        "Defer every task matching a filter, optionally to a new date, or back "
        "to the backlog when no date is given. Apps immediately and can be "
        "undone as a batch."
    ),
    input_schema=BulkDeferInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_bulk_defer,
    summarize=_summarize_bulk("Defer"),
)


# --- Hidden batch restore (the non-destructive bulk undo) --------------------


class RestoreTasksBatchInput(BaseModel):
    tasks: list[RestoreTaskInput] = Field(
        default_factory=list,
        description="Captured task snapshots to restore, one per affected task.",
    )


class RestoreTasksBatchOutput(BaseModel):
    task_ids: list[str]


@typed_runner(RestoreTasksBatchInput)
async def _run_restore_batch(
    context: CapabilityContext, params: RestoreTasksBatchInput
) -> CapabilityResult:
    restored: list[str] = []
    for item in params.tasks:
        task = await _load_task(context, item.task_id)
        data = item.model_dump(exclude_unset=True, exclude={"task_id"})
        # One domain restore per task, so each runs the same obligations
        # (transition log, reminder resync, ``tasks`` Effect) as its forward write.
        await tasks_service.restore_task(context.db, task, data)
        restored.append(task.id)
    return CapabilityResult(
        output=RestoreTasksBatchOutput(task_ids=restored).model_dump(mode="json")
    )


restore_batch_capability = Capability(
    name="tasks.restore_batch",
    description=(
        "Internal: restore a batch of tasks to previously captured states. Used "
        "only to undo a bulk write and never called directly."
    ),
    input_schema=RestoreTasksBatchInput,
    output_schema=RestoreTasksBatchOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_batch,
    hidden=True,
)
