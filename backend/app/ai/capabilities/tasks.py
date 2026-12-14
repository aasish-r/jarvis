"""Task Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here. The
read capability renders list/board/backlog/today View Components, and every write
capability returns an `UndoSpec` pointing at the hidden `tasks.restore` capability
so the Conversation can offer a one-click undo (ADR-0001, ADR-0002). The write/
undo cycle itself (load, snapshot, dispatch, reload, `UndoSpec`) lives once in
`task_writes.py`; create and delete stay bespoke because their inverse is a
different capability.
"""

from datetime import date, time
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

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
from app.ai.capabilities.task_writes import (
    TASK_NON_RESTORABLE,
    TaskMutationOutput,
    TaskSummary,
    load_task,
    summarize_task,
    task_output,
    task_undo_params,
    task_write,
)
from app.ai.capabilities.views import render
from app.ai.serialization import restore_input_model
from app.ai.task_similarity import SimilarTaskSummary
from app.config import settings
from app.core.time import today as today_helper
from app.domains.tasks import creation
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.quota import is_quota_series, quota_statuses
from app.domains.tasks.recurrence import repeat_label
from app.domains.tasks.schemas import LifeArea, RepeatRuleInput, TaskFilter
from app.domains.tasks.whiteboard import read_whiteboard

TaskView = Literal["list", "board", "backlog", "today", "whiteboard"]


def _task_payloads(tasks) -> list[dict]:
    return [summarize_task(task).model_dump(mode="json") for task in tasks]


# --- tasks.list: one read capability, four task views -----------------------


class ListTasksInput(BaseModel):
    status: str | None = Field(
        default=None,
        description="Status filter: 'open' (all not done) or a status name.",
    )
    priority: int | None = Field(default=None, ge=1, le=5, description="Priority 1-5.")
    life_area: LifeArea | None = Field(default=None, description="Only 'work' or 'personal' tasks.")
    goal_id: str | None = Field(default=None, description="Only tasks linked to this goal.")
    due_after: date | None = Field(default=None, description="Due on or after (inclusive).")
    due_before: date | None = Field(default=None, description="Due before (exclusive).")
    created_after: date | None = Field(default=None, description="Created on or after (inclusive).")
    created_before: date | None = Field(default=None, description="Created before (exclusive).")
    scheduled_after: date | None = Field(
        default=None, description="Scheduled on or after (inclusive)."
    )
    scheduled_before: date | None = Field(default=None, description="Scheduled before (exclusive).")
    unscheduled: bool | None = Field(default=None, description="Only tasks with no scheduled date.")
    recurring: bool | None = Field(
        default=None,
        description="true = repeating, false = one-off.",
    )
    query: str | None = Field(
        default=None,
        description="Free text over title and description.",
    )
    view: TaskView = Field(
        default="list",
        description="'list', 'board', 'backlog', 'today', or 'whiteboard'.",
    )


class ListTasksOutput(BaseModel):
    view: str
    tasks: list[TaskSummary]
    board: dict[str, list[TaskSummary]] | None = None
    #: Today view only: ids of tasks carried over from an earlier day (overdue).
    carried_ids: list[str] | None = None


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
        recurring=params.recurring,
        query=params.query,
    )
    if params.view == "board":
        buckets = await tasks_service.list_board_tasks(
            context.db, context.user_id, filters=narrowing
        )
        board = {
            name: [summarize_task(task) for task in bucket] for name, bucket in buckets.items()
        }
        flat = [task for bucket in board.values() for task in bucket]
        output = ListTasksOutput(view="board", tasks=flat, board=board)
        view = render(
            component_id="tasks.board",
            params={
                "board": {
                    name: [task.model_dump(mode="json") for task in bucket]
                    for name, bucket in board.items()
                }
            },
        )
    elif params.view == "backlog":
        tasks = await tasks_service.list_backlog(context.db, context.user_id, filters=narrowing)
        output = ListTasksOutput(view="backlog", tasks=[summarize_task(t) for t in tasks])
        view = render(
            component_id="tasks.backlog",
            params={"tasks": _task_payloads(tasks)},
        )
    elif params.view in ("today", "whiteboard"):
        today_d = await today_helper(context.db, context.user_id)
        # "Today" is the board's TODAY zone, the same read the web and phone Home
        # use: open tasks scheduled today or earlier (carried ones included).
        board = await read_whiteboard(context.db, context.user_id, day=today_d)
        ids = [c.task_id for c in board.zones.today if c.status != "skipped"]
        if narrowing.model_dump(exclude_none=True):
            allowed = {
                t.id
                for t in await tasks_service.list_tasks(
                    context.db, context.user_id, filters=narrowing
                )
            }
            ids = [i for i in ids if i in allowed]
        rows = {
            t.id: t
            for t in (
                await context.db.execute(
                    select(Task).where(Task.user_id == context.user_id, Task.id.in_(ids))
                )
            )
            .scalars()
            .all()
        }
        tasks = [rows[i] for i in ids if i in rows]
        carried = [
            t.id for t in tasks if t.scheduled_date is not None and t.scheduled_date < today_d
        ]
        output = ListTasksOutput(
            view=params.view, tasks=[summarize_task(t) for t in tasks], carried_ids=carried
        )
        if params.view == "whiteboard":
            # The whiteboard self-fetches its whole board; the output carries its
            # TODAY zone so the reply can speak about today (#580).
            view = render(component_id="tasks.whiteboard", params={})
        else:
            view = render(
                component_id="tasks.today",
                params={"date": today_d.isoformat(), "tasks": _task_payloads(tasks)},
            )
    else:
        tasks = await tasks_service.list_tasks(
            context.db,
            context.user_id,
            filters=narrowing.model_copy(update={"status": params.status}),
        )
        output = ListTasksOutput(view="list", tasks=[summarize_task(t) for t in tasks])
        view = render(
            component_id="tasks.list",
            params={"tasks": _task_payloads(tasks)},
        )
    return CapabilityResult(output=output.model_dump(mode="json"), views=[view])


list_tasks_capability = Capability(
    name="tasks.list",
    memory_domain="planning",
    description=(
        "List tasks as a list, board, backlog, today, or whiteboard view. Filter by status, "
        "priority, life area, goal, date windows, unscheduled, repeating, or free "
        "text. Use to see, find, or review tasks, and before acting on a task named "
        "by description rather than id."
    ),
    input_schema=ListTasksInput,
    output_schema=ListTasksOutput,
    permission_scope=PermissionScope.read,
    core=True,
    run=_run_list,
)


# --- Write capabilities -----------------------------------------------------


class CreateTaskInput(BaseModel):
    title: str = Field(min_length=1, max_length=500, description="Short task title.")
    description: str | None = Field(default=None, description="Optional longer detail.")
    priority: int | None = Field(default=None, ge=1, le=5, description="Priority 1-5.")
    life_area: str | None = Field(default=None, description="'work' or 'personal'.")
    goal_id: str | None = Field(
        default=None,
        description="Goal id to link.",
    )
    due_date: date | None = Field(default=None, description="Optional due date.")
    scheduled_date: date | None = Field(default=None, description="Optional scheduled date.")
    scheduled_time: time | None = Field(
        default=None,
        description=(
            "Optional local time for the scheduled date (HH:MM). A scheduled date "
            "with a time is what makes the task time the user's reminder; use the "
            "next occurrence of a remembered fact for 'when X happens' asks."
        ),
    )
    estimated_minutes: int | None = Field(default=None, ge=1, description="Optional estimate.")
    repeat: RepeatRuleInput | None = Field(
        default=None,
        description=(
            "Repeat rule. cadence='quota' + period='week' + target_count for "
            "'N times a week, any day' (no weekdays); otherwise freq/interval/"
            "weekdays/month_day/until/count for one task per scheduled day."
        ),
    )
    confirm_similar: bool = Field(
        default=False,
        description="Only after the user agrees to create another.",
    )


class CreateTaskOutput(BaseModel):
    """A created task id (normal case) or the created series' identity.

    A future-start rule ("pay rent on the 1st" created on the 20th) creates no
    task row yet, so the output carries the read-only series identity and its
    first occurrence date instead of inventing a future task.
    """

    task_id: str | None = None
    title: str | None = None
    series_id: str | None = None
    repeat_label: str | None = None
    missed: bool = False
    first_occurrence_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    target_count: int | None = None
    # Nothing was written: the user already has an **open** task with this meaning.
    needs_clarification: bool = False
    question: str | None = None
    similar_tasks: list[SimilarTaskSummary] = Field(default_factory=list)
    # The task WAS created. ``completed_match`` is a same-intent task the user
    # completed recently: context, not a blocker (ADR-0039 amendment). Name it
    # and offer the two choices ("Repeat it" / "Create new") without asking.
    completed_match: SimilarTaskSummary | None = None
    completed_match_note: str | None = None


def _similar_task_name(task: SimilarTaskSummary) -> str:
    """How the question names one match; a row-less series has no number yet."""
    if task.reference_number is not None:
        return f"#{task.reference_number} {task.title}"
    if task.scheduled_date is not None:
        return f"{task.title} (repeating, next on {task.scheduled_date.isoformat()})"
    return f"{task.title} (repeating)"


def _similar_task_question(similar: list[SimilarTaskSummary]) -> str:
    names = ", ".join(_similar_task_name(task) for task in similar)
    noun = "task" if len(similar) == 1 else "tasks"
    return (
        f"You already have {noun} that looks like this: {names}. "
        "Do you want to create another one anyway?"
    )


def _completed_context(created: creation.TaskCreation) -> dict:
    """The completed-match context fields a created output carries."""
    return {
        "completed_match": created.completed_match,
        "completed_match_note": created.completed_match_note,
    }


@typed_runner(CreateTaskInput)
async def _run_create(context: CapabilityContext, params: CreateTaskInput) -> CapabilityResult:
    # One creation path: the tasks creation service owns the ADR-0039 duplicate
    # question and the write. A same-intent **open** task is returned to the model
    # as a clarification ("nothing was saved; ask the user") instead of creating a
    # second row; a retry with confirm_similar=true is the user's yes. A task the
    # user **completed** recently is context: the create happens and the output
    # names the match so the Assistant can say "repeat it or create new".
    # The model call goes through the Capability's injected client seam
    # (ADR-0010) on the configured cheap tier; a test context without a factory
    # lets the creation service resolve the same tier.
    llm = context.llm(settings.task_similarity_model) if context.llm_factory is not None else None
    payload = params.model_dump(mode="json", exclude_none=True)
    payload.pop("confirm_similar", None)
    created_request = await creation.create_task_request(
        context.db,
        context.user_id,
        payload=payload,
        source=creation.TaskCreationSource.user,
        confirm_similar=params.confirm_similar,
        llm=llm,
    )
    if created_request.duplicates:
        output = CreateTaskOutput(
            needs_clarification=True,
            question=_similar_task_question(list(created_request.duplicates)),
            similar_tasks=list(created_request.duplicates),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))
    detail = created_request.detail
    creation_undo = created_request.undo()
    if "task_id" not in detail:
        if "period_start" in detail:
            # A quota creates no row: report the current period and target, and
            # keep the same whole-creation undo.
            output = CreateTaskOutput(
                series_id=detail["series_id"],
                repeat_label=detail["repeat_label"],
                period_start=date.fromisoformat(detail["period_start"]),
                period_end=date.fromisoformat(detail["period_end"]),
                target_count=detail["target_count"],
                **_completed_context(created_request),
            )
            return CapabilityResult(
                output=output.model_dump(mode="json"),
                undo=UndoSpec(
                    capability=creation_undo.capability,
                    params=creation_undo.params,
                ),
            )
        output = CreateTaskOutput(
            series_id=detail["series_id"],
            repeat_label=detail["repeat_label"],
            first_occurrence_date=detail["first_occurrence_date"],
            **_completed_context(created_request),
        )
        return CapabilityResult(
            output=output.model_dump(mode="json"),
            undo=UndoSpec(
                capability=creation_undo.capability,
                params=creation_undo.params,
            ),
        )
    created = await tasks_service.get_task(context.db, context.user_id, detail["task_id"])
    if created is None:
        raise LookupError(f"Task not found: {detail['task_id']}")
    summary = summarize_task(created)
    output = CreateTaskOutput(
        task_id=summary.id,
        title=summary.title,
        series_id=summary.series_id,
        repeat_label=summary.repeat_label,
        missed=summary.missed,
        **_completed_context(created_request),
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability=creation_undo.capability, params=creation_undo.params),
    )


create_task_capability = Capability(
    name="tasks.create",
    label="Add task",
    # Scheduling (a date or a time) is planning; a plain list add carries no rules.
    memory_domain=lambda params: (
        "planning"
        if params.scheduled_date is not None or params.scheduled_time is not None
        else None
    ),
    description=(
        "Create a task — a commitment the user has decided to do ('add', "
        "'capture', 'remember'). When the user lists several commitments, create "
        "one task per item. Candidates and options the user is only considering "
        "are notes, and a discussion weighing them is one decision task: never "
        "create a task per candidate. Repeat schedules ('work out "
        "every day', 'pay rent on the 1st') go in repeat: one task per scheduled "
        "day; a future first occurrence returns the series identity + "
        "first_occurrence_date, never a future row. Link a named goal with goal_id. "
        "An open same-meaning task creates nothing (needs_clarification + "
        "similar_tasks): name it, ask, re-call with confirm_similar true only after "
        "the user agrees. If created with completed_match, the user recently "
        "finished that task: name it, offer 'Repeat it' / 'Create new' from "
        "completed_match_note, do not ask. Applies immediately; undoable."
    ),
    input_schema=CreateTaskInput,
    output_schema=CreateTaskOutput,
    permission_scope=PermissionScope.write,
    core=True,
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


def _delete_summary(task: Task) -> str:
    """Context-aware delete copy: one day of a repeat, a stopped series, or a one-off.

    The internal series is never a noun the user edits, so the copy describes
    what the user experiences: deleting a live occurrence removes that day and
    the repeat continues; a stopped series' occurrence is just a day; a one-off
    is the task itself.
    """
    series = task.__dict__.get("series")
    if task.series_id is None or series is None:
        return f"Delete '{task.title}'"
    if series.ended_at is not None:
        return f"Delete this day's occurrence of '{task.title}' — the repeat has already stopped."
    label = repeat_label(series)
    cadence = f" ({label})" if label else ""
    return f"Delete this day's occurrence of '{task.title}'{cadence} — the repeat continues."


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
        summary=_delete_summary(task),
        items=[ConfirmationItem(id=task.id, label=task.title)],
    )


delete_task_capability = Capability(
    name="tasks.delete",
    label="Delete task",
    description=(
        "Delete a task. For one day of a repeating task removes only that day and "
        "the repeat continues; to stop the series search for 'update task' and set "
        "repeat null. Destructive: requires confirmation; undoable."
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


class UpdateTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to update.")
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    life_area: str | None = Field(default=None, description="'work' or 'personal'.")
    due_date: date | None = None
    estimated_minutes: int | None = Field(default=None, ge=1)
    repeat: RepeatRuleInput | None = Field(
        default=None,
        description="Rule from now, or null to end it. Repeating tasks only.",
    )


@typed_runner(UpdateTaskInput)
async def _run_update(context: CapabilityContext, params: UpdateTaskInput) -> CapabilityResult:
    return await task_write(
        context,
        "update",
        task_id=params.task_id,
        payload=params.model_dump(exclude_unset=True, exclude={"task_id"}),
    )


update_task_capability = Capability(
    name="tasks.update",
    label="Edit task",
    description=(
        "Update a task's title, description, priority, life area, due date, or "
        "estimate. repeat changes the rule from now; null stops it. For a planner "
        "slot search for 'update slot'. Applies immediately; undoable."
    ),
    input_schema=UpdateTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_update,
)


class RescheduleTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to reschedule.")
    scheduled_date: date = Field(description="Date to schedule the task for.")
    scheduled_time: time | None = Field(default=None, description="Optional time of day.")


@typed_runner(RescheduleTaskInput)
async def _run_reschedule(
    context: CapabilityContext, params: RescheduleTaskInput
) -> CapabilityResult:
    return await task_write(
        context,
        "schedule",
        task_id=params.task_id,
        payload={
            "schedule_date": params.scheduled_date,
            "schedule_time": params.scheduled_time,
        },
    )


reschedule_task_capability = Capability(
    name="tasks.reschedule",
    label="Reschedule task",
    memory_domain="planning",
    description=(
        "Reschedule a task to a specific date and optional time. For a later date "
        "or the backlog search for 'defer task'. Applies immediately; undoable."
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
    return await task_write(context, "complete", task_id=params.task_id)


complete_task_capability = Capability(
    name="tasks.complete",
    label="Complete task",
    description=(
        "Mark a task complete. For a planner slot use planner__complete_slot "
        "instead. Applies immediately; undoable."
    ),
    input_schema=CompleteTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_complete,
)


class SkipTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to skip.")
    reason: str | None = Field(default=None, description="Optional reason for skipping.")


@typed_runner(SkipTaskInput)
async def _run_skip(context: CapabilityContext, params: SkipTaskInput) -> CapabilityResult:
    return await task_write(
        context,
        "skip",
        task_id=params.task_id,
        payload={"skip_reason": params.reason},
    )


skip_task_capability = Capability(
    name="tasks.skip",
    label="Skip task",
    description=("Skip a task without completing it. Applies immediately; undoable."),
    input_schema=SkipTaskInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_skip,
)


class StartTaskInput(BaseModel):
    task_id: str = Field(description="Id of the task to start.")


@typed_runner(StartTaskInput)
async def _run_start(context: CapabilityContext, params: StartTaskInput) -> CapabilityResult:
    return await task_write(context, "start", task_id=params.task_id)


start_task_capability = Capability(
    name="tasks.start",
    label="Start task",
    description=(
        "Move a task to in progress. For a focus session use planner__start_focus "
        "instead. Applies immediately; undoable."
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
        description="Defer to this date; omit to move it to the backlog.",
    )
    reason: str | None = Field(default=None, description="Optional reason for deferring.")


@typed_runner(DeferTaskInput)
async def _run_defer(context: CapabilityContext, params: DeferTaskInput) -> CapabilityResult:
    return await task_write(
        context,
        "defer",
        task_id=params.task_id,
        payload={"defer_until": params.new_date, "defer_reason": params.reason},
    )


defer_task_capability = Capability(
    name="tasks.defer",
    label="Defer task",
    description=(
        "Defer a task to a later date, or back to the backlog when no date is "
        "given. For an exact date search for 'reschedule task'. Applies "
        "immediately; undoable."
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
    return await task_write(
        context,
        "reorder",
        task_id=params.task_id,
        payload={
            "before_task_id": params.before_task_id,
            "after_task_id": params.after_task_id,
        },
    )


reorder_task_capability = Capability(
    name="tasks.reorder",
    label="Reorder task",
    description=(
        "Reorder a task just before or after another task: pass exactly one of "
        "before_task_id or after_task_id. Applies immediately; undoable."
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
    exclude=TASK_NON_RESTORABLE,
)


@typed_runner(RestoreTaskInput)
async def _run_restore(context: CapabilityContext, params: RestoreTaskInput) -> CapabilityResult:
    task = await load_task(context, params.task_id)
    data = params.model_dump(exclude_unset=True, exclude={"task_id"})
    task = await tasks_service.restore_task(context.db, task, data)
    return CapabilityResult(output=task_output(task))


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


# --- Hidden series undo (rule edit / stop / from-now composite) --------------
#
# The internal series anchor is never a user-visible noun, so these inverses are
# hidden from the model: they exist only so an ordinary task write's UndoSpec can
# put the series back. No route, no confirmation, no capability description is
# routable (T8 owns any future copy).

RestoreSeriesInput = restore_input_model(
    TaskSeries,
    id_field="series_id",
    name="RestoreSeriesInput",
)


class RestoreSeriesOutput(BaseModel):
    series_id: str


@typed_runner(RestoreSeriesInput)
async def _run_restore_series(
    context: CapabilityContext, params: RestoreSeriesInput
) -> CapabilityResult:
    series = await tasks_service.get_owned_series(context.db, context.user_id, params.series_id)
    data = params.model_dump(exclude_unset=True, exclude={"series_id"})
    await tasks_service.restore_series(context.db, series, data)
    return CapabilityResult(output=RestoreSeriesOutput(series_id=series.id).model_dump(mode="json"))


restore_series_capability = Capability(
    name="tasks.restore_series",
    description=(
        "Internal: restore a repeating series' rule anchor to a previously "
        "captured state. Used only to undo a rule edit or a stop, never called "
        "directly."
    ),
    input_schema=RestoreSeriesInput,
    output_schema=RestoreSeriesOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_series,
    hidden=True,
)


# Composite inverse for a from-now edit: the named row snapshot plus the anchor
# snapshot, so one undo restores both halves coherently.
RestoreOccurrenceInput = restore_input_model(
    Task,
    id_field="task_id",
    name="RestoreOccurrenceInput",
    exclude=TASK_NON_RESTORABLE,
    extra_fields={
        "series_id": (str | None, None),
        "series": (dict[str, Any] | None, None),
    },
)


@typed_runner(RestoreOccurrenceInput)
async def _run_restore_occurrence(
    context: CapabilityContext, params: RestoreOccurrenceInput
) -> CapabilityResult:
    task = await load_task(context, params.task_id)
    data = params.model_dump(exclude_unset=True, exclude={"task_id", "series_id", "series"})
    await tasks_service.restore_task(context.db, task, data)
    if params.series_id and params.series is not None:
        series_input = RestoreSeriesInput.model_validate(
            {"series_id": params.series_id, **params.series}
        )
        series = await tasks_service.get_owned_series(
            context.db, context.user_id, series_input.series_id
        )
        await tasks_service.restore_series(
            context.db,
            series,
            series_input.model_dump(exclude_unset=True, exclude={"series_id"}),
        )
    updated = await load_task(context, params.task_id)
    return CapabilityResult(output=task_output(updated))


restore_occurrence_capability = Capability(
    name="tasks.restore_occurrence",
    description=(
        "Internal: restore a from-now occurrence edit, both the row and its "
        "series anchor. Used only to undo a write and never called directly."
    ),
    input_schema=RestoreOccurrenceInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_occurrence,
    hidden=True,
)


# --- Quota cadence: log a completion, change the series ----------------------
#
# A quota ("3 times a week, any day") has no scheduled day to tick, so the user
# gesture is "log it" and the target/cadence edit is addressed at the series.
# Both are ordinary writes over the same anchor; neither is a new noun.


class LogQuotaOccurrenceInput(BaseModel):
    series_id: str | None = Field(
        default=None, description="Quota series id when known (from a prior list)."
    )
    title: str | None = Field(
        default=None, description="Quota title when the id is unknown, e.g. 'work out'."
    )
    day: date | None = Field(
        default=None, alias="date", description="Local day it happened (defaults to today)."
    )
    count: int = Field(
        default=1,
        ge=1,
        description="Completions this log records (2 for 'I worked out twice today').",
    )


class LogQuotaOccurrenceOutput(TaskMutationOutput):
    series_id: str
    done_this_week: int
    target_count: int
    progress_label: str


async def _resolve_quota_series(
    context: CapabilityContext, series_id: str | None, title: str | None
) -> TaskSeries:
    if series_id:
        series = await tasks_service.get_owned_series(context.db, context.user_id, series_id)
        if not is_quota_series(series):
            raise ValueError("that repeating task is not a quota; tick its scheduled day instead")
        return series
    if not title:
        raise ValueError("give the quota's series_id or its title")
    result = await context.db.execute(
        select(TaskSeries).where(
            TaskSeries.user_id == context.user_id,
            TaskSeries.cadence == "quota",
            TaskSeries.ended_at.is_(None),
        )
    )
    quotas = list(result.scalars().all())
    wanted = title.strip().lower()
    exact = [series for series in quotas if series.title.strip().lower() == wanted]
    matches = exact or [series for series in quotas if wanted in series.title.strip().lower()]
    if not matches:
        raise ValueError(f"I couldn't find a quota called '{title}'")
    if len(matches) > 1:
        names = ", ".join(series.title for series in matches)
        raise ValueError(f"there are several quotas like that ({names}); which one?")
    return matches[0]


@typed_runner(LogQuotaOccurrenceInput)
async def _run_log_occurrence(
    context: CapabilityContext, params: LogQuotaOccurrenceInput
) -> CapabilityResult:
    series = await _resolve_quota_series(context, params.series_id, params.title)
    day = params.day or await today_helper(context.db, context.user_id)
    task = await tasks_service.log_quota_occurrence(
        context.db, context.user_id, series, day, params.count
    )
    [status] = [
        item
        for item in await quota_statuses(
            context.db, context.user_id, day=day, series_ids=[series.id]
        )
    ]
    payload = task_output(task)
    payload.pop("series_id", None)  # re-added below as the quota's anchor id
    output = LogQuotaOccurrenceOutput(
        **payload,
        series_id=series.id,
        done_this_week=status.done,
        target_count=status.target,
        progress_label=status.progress_label,
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="tasks.discard_occurrence", params={"task_id": task.id}),
    )


log_quota_occurrence_capability = Capability(
    name="tasks.log_quota",
    label="Log quota",
    day_param="day",
    description=(
        "Log a quota completion ('3 times a week, any day') — the user says "
        "'I worked out' (count 2 for twice). Resolve it by series_id or title; "
        "one counted row per local day. Undoable."
    ),
    input_schema=LogQuotaOccurrenceInput,
    output_schema=LogQuotaOccurrenceOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_occurrence,
)


class UpdateSeriesInput(BaseModel):
    series_id: str = Field(description="Id of the repeating series to change.")
    repeat: RepeatRuleInput | None = Field(
        default=None,
        description="New rule (quota target, or fixed days), or null to stop it.",
    )


class UpdateSeriesOutput(BaseModel):
    series_id: str
    repeat_label: str | None = None
    target_count: int | None = None
    stopped: bool = False


@typed_runner(UpdateSeriesInput)
async def _run_update_series(
    context: CapabilityContext, params: UpdateSeriesInput
) -> CapabilityResult:
    series = await tasks_service.get_owned_series(context.db, context.user_id, params.series_id)
    series = await tasks_service.update_task_series(
        context.db, context.user_id, series, params.repeat
    )
    output = UpdateSeriesOutput(
        series_id=series.id,
        repeat_label=repeat_label(series),
        target_count=series.target_count,
        stopped=series.ended_at is not None,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


update_series_capability = Capability(
    name="tasks.update_series",
    label="Edit repeating task",
    description=(
        "Change a quota's target/cadence ('make it 4 times', 'instead Mon/Wed/Fri') "
        "or stop it (repeat null). A quota has no day to edit, so this addresses "
        "the series itself. Applies immediately."
    ),
    input_schema=UpdateSeriesInput,
    output_schema=UpdateSeriesOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_series,
)


class DiscardOccurrenceInput(BaseModel):
    task_id: str = Field(description="Id of the logged quota completion to undo.")


class DiscardOccurrenceOutput(BaseModel):
    task_id: str


@typed_runner(DiscardOccurrenceInput)
async def _run_discard_occurrence(
    context: CapabilityContext, params: DiscardOccurrenceInput
) -> CapabilityResult:
    task = await load_task(context, params.task_id)
    if task.quota_target is None:
        raise ValueError("that row is not a quota completion")
    await tasks_service.delete_task(context.db, task)
    return CapabilityResult(output=DiscardOccurrenceOutput(task_id=task.id).model_dump())


discard_occurrence_capability = Capability(
    name="tasks.discard_occurrence",
    description=(
        "Internal: undo one quota log by soft-deleting the completion row. Used "
        "only to undo a log and never called directly."
    ),
    input_schema=DiscardOccurrenceInput,
    output_schema=DiscardOccurrenceOutput,
    permission_scope=PermissionScope.write,
    run=_run_discard_occurrence,
    hidden=True,
)


# Internal inverse of a repeating-task create: the whole series is discarded,
# not one day (the user-visible delete) and not stopped (the user-visible update
# with a null repeat). Hidden: only a create's UndoSpec names it.
class DiscardSeriesInput(BaseModel):
    series_id: str = Field(description="Id of the internal repeating series to discard.")
    occurrence_ids: list[str] = Field(
        default_factory=list,
        description="Occurrence rows the create produced; informational, they are re-queried.",
    )


class DiscardSeriesOutput(BaseModel):
    series_id: str
    task_ids: list[str]


@typed_runner(DiscardSeriesInput)
async def _run_discard_series(
    context: CapabilityContext, params: DiscardSeriesInput
) -> CapabilityResult:
    removed = await tasks_service.discard_series(context.db, context.user_id, params.series_id)
    output = DiscardSeriesOutput(series_id=params.series_id, task_ids=[task.id for task in removed])
    return CapabilityResult(output=output.model_dump(mode="json"))


discard_series_capability = Capability(
    name="tasks.discard_series",
    description=(
        "Internal: undo the creation of a repeating task series by removing its "
        "occurrences and ending the anchor so no future day is generated. Used "
        "only to undo a create and never called directly."
    ),
    input_schema=DiscardSeriesInput,
    output_schema=DiscardSeriesOutput,
    permission_scope=PermissionScope.write,
    run=_run_discard_series,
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
    label="Delete tasks",
    description=(
        "Delete every task matching a filter ('clear the backlog'). For one task "
        "by id search for 'delete task'. Destructive: requires confirmation; "
        "undoable."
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
    tasks = await tasks_service.list_bulk_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [task_undo_params("complete", task) for task in tasks]
    await tasks_service.complete_tasks(context.db, tasks)
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_complete_capability = Capability(
    name="tasks.bulk_complete",
    label="Complete tasks",
    description=(
        "Mark every task matching a filter complete ('mark everything from today "
        "done'). For one task use tasks__complete. Applies immediately; undoable as "
        "a batch."
    ),
    input_schema=BulkCompleteInput,
    output_schema=BulkMutationOutput,
    permission_scope=PermissionScope.write,
    core=True,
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
        default=None, description="Nullable fields to clear."
    )


def _bulk_update_filter(params: BulkUpdateInput) -> TaskFilter:
    """The match predicate for a bulk update: the inherited TaskFilter fields."""
    return TaskFilter(**params.model_dump(include=set(TaskFilter.model_fields)))


def _summarize_bulk_update(params: BulkUpdateInput) -> str:
    return _bulk_summary("Update", _bulk_update_filter(params))


@typed_runner(BulkUpdateInput)
async def _run_bulk_update(context: CapabilityContext, params: BulkUpdateInput) -> CapabilityResult:
    tasks = await tasks_service.list_bulk_tasks(
        context.db, context.user_id, _bulk_update_filter(params)
    )
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    data: dict = {}
    for source, target in _BULK_UPDATE_TARGETS.items():
        if source in params.model_fields_set:
            data[target] = getattr(params, source)
    for field in params.clear_fields or []:
        data[field] = None
    if not data:
        raise ValueError("bulk_update requires at least one field to change")
    snapshots = [task_undo_params("update", task, data) for task in tasks]
    await tasks_service.update_tasks(context.db, tasks, data)
    output = _bulk_output(tasks)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec("tasks.restore_batch", {"tasks": snapshots}),
    )


bulk_update_capability = Capability(
    name="tasks.bulk_update",
    label="Edit tasks",
    description=(
        "Set fields on every task matching a filter: set_* are new values, "
        "clear_fields clears, other fields only filter. Applies immediately; "
        "undoable as a batch."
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

    scheduled_date: date = Field(description="New date for every match.")
    scheduled_time: time | None = Field(default=None, description="Optional time of day.")


@typed_runner(BulkRescheduleInput)
async def _run_bulk_reschedule(
    context: CapabilityContext, params: BulkRescheduleInput
) -> CapabilityResult:
    tasks = await tasks_service.list_bulk_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [task_undo_params("schedule", task) for task in tasks]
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
    label="Reschedule tasks",
    memory_domain="planning",
    description=(
        "Reschedule all tasks matching a filter to one date and time. For later "
        "dates or the backlog search for 'bulk defer'. Applies immediately; "
        "undoable."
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
        description="Defer to this date; omit for the backlog.",
    )
    reason: str | None = Field(default=None, description="Optional reason for deferring.")


@typed_runner(BulkDeferInput)
async def _run_bulk_defer(context: CapabilityContext, params: BulkDeferInput) -> CapabilityResult:
    tasks = await tasks_service.list_bulk_tasks(context.db, context.user_id, params)
    if not tasks:
        return CapabilityResult(output=BulkMutationOutput(matched=0, task_ids=[]).model_dump())
    snapshots = [
        task_undo_params("defer", task, {"defer_until": params.new_date}) for task in tasks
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
    label="Defer tasks",
    description=(
        "Defer every task matching a filter to a later date, or to the backlog "
        "when no date is given. Applies immediately; undoable."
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
        task = await load_task(context, item.task_id)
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
