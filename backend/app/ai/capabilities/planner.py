"""The planning Capabilities.

`planner.plan_day` is a thin wrapper over the existing AI day-planner service:
it assembles the day's context through `compute_day`, runs `DayPlanner.generate`
(which does its own model reasoning and deterministic validation), and surfaces
the validated proposal as a `planner.dayPlan` View Component. The Assistant does
not duplicate any planning logic here.

The rest are thin wrappers over `app.domains.planner.service`: slot create /
update / delete, accepting or rejecting a proposed block, and resolving a
session check-in. Every write returns an `UndoSpec` pointing at a hidden restore
capability (or at `planner.delete_slot` for a create), so the Conversation can
offer a one-click undo (ADR-0001, ADR-0002). `planner.delete_slot` is
destructive and stages a `PendingAction` for confirmation.
"""

from datetime import UTC, datetime, time
from datetime import date as date_type
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai.audit import log_llm_call
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.ai.day_planner import DayPlanner
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.time import today
from app.domains.planner.compute_day import compute_day
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.planner.schemas import MissedReason
from app.domains.planner.service import (
    cancel_slot,
    create_session_feedback,
    create_slot,
    delete_session_feedback,
    get_session_feedback,
    get_slot,
    mark_session_done,
    mark_session_missed,
    sync_slot_notifications,
    update_session_feedback,
    update_slot,
)

PLAN_DAY_COMPONENT_ID = "planner.dayPlan"
SESSION_RESOLUTION_COMPONENT_ID = "planner.sessionResolution"
SESSION_RESOLUTION_TITLE = "Session check-in"

_RESOLVABLE_STATUSES = ("planned", "done", "missed")
_RESOLVABLE_BLOCK_TYPES = ("focus", "task")

BlockType = Literal["task", "focus", "break", "personal", "meeting"]
LifeArea = Literal["work", "personal"]
EffortCategory = Literal["deep_work", "errand", "admin", "creative", "social", "exercise"]
SlotSource = Literal["manual", "ai", "telegram"]


class PlanDayInput(BaseModel):
    date: str | None = Field(
        default=None,
        description="Day to plan as YYYY-MM-DD. Defaults to the user's today.",
    )
    planning_answer: str | None = Field(
        default=None,
        description=(
            "The user's answer to a tradeoff question the previous plan run asked, "
            "used to resolve which priority leads."
        ),
    )


class PlanDayOutput(BaseModel):
    date: str
    error: bool = False
    plan_summary: str | None = None
    block_count: int = 0
    skipped_count: int = 0
    attempts: int = 0
    question: dict | None = None
    violations: list[dict] = Field(default_factory=list)


def _get_planner_llm() -> LiteLLMClient:
    """The planner's own model client (its reasoning is separate from the turn)."""
    return LiteLLMClient(model=settings.planning_model, api_key=settings.llm_api_key)


def _task_titles(day_plan) -> dict[str, str]:
    """Map task ids to titles so the View Component can label proposed blocks."""
    titles = {task.id: task.title for task in day_plan.unscheduled_tasks}
    for block in day_plan.scheduled_blocks:
        for task in block.tasks or []:
            titles.setdefault(task.id, task.title)
    return titles


@typed_runner(PlanDayInput)
async def _run(context: CapabilityContext, params: PlanDayInput) -> CapabilityResult:
    if params.date is not None:
        try:
            day = date_type.fromisoformat(params.date)
        except ValueError as exc:
            raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc
    else:
        day = await today(context.db, context.user_id)

    day_plan = await compute_day(context.db, context.user_id, day)
    planner = DayPlanner(_get_planner_llm())
    result = await planner.generate(
        context.db,
        context.user_id,
        day_plan,
        planning_answer=params.planning_answer,
    )

    if result.get("error"):
        output = PlanDayOutput(
            date=day.isoformat(),
            error=True,
            attempts=result.get("attempts", 0),
            violations=result.get("violations", []),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))

    if result.get("question"):
        # The planner is waiting on a tradeoff choice; the Assistant asks it and
        # calls back with planning_answer, so there is no view to render yet.
        output = PlanDayOutput(
            date=day.isoformat(),
            question=result["question"],
            attempts=result.get("attempts", 0),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))

    proposal = result["proposal"]
    output = PlanDayOutput(
        date=day.isoformat(),
        plan_summary=proposal.get("plan_summary"),
        block_count=len(proposal.get("blocks", [])),
        skipped_count=len(proposal.get("skipped_tasks", [])),
        attempts=result.get("attempts", 0),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            ViewReference(
                component_id=PLAN_DAY_COMPONENT_ID,
                title="Your day plan",
                params={
                    "date": day.isoformat(),
                    "proposal": proposal,
                    "task_titles": _task_titles(day_plan),
                    "soft_warnings": result.get("soft_warnings", []),
                },
            )
        ],
    )


plan_day_capability = Capability(
    name="planner.plan_day",
    description=(
        "Plan the user's day by scheduling their pending tasks into time blocks. "
        "Use this whenever the user asks to plan their day. It runs the planner's "
        "own reasoning and renders the proposed plan as a view the user can accept "
        "or reject block by block."
    ),
    input_schema=PlanDayInput,
    output_schema=PlanDayOutput,
    permission_scope=PermissionScope.read,
    run=_run,
)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def build_session_resolution_payload(
    block: TimeBlock, feedback: SessionFeedback | None
) -> dict[str, Any]:
    """The `planner.sessionResolution` payload.

    Shared by the notification seed and by the resolve action's refreshed view,
    so both render from the same block + feedback shape.
    """
    return {
        "block": {
            "id": block.id,
            "title": block.title,
            "starts_at": _iso(block.starts_at),
            "ends_at": _iso(block.ends_at),
            "block_type": block.block_type,
            "effort_category": block.effort_category,
            "life_area": block.life_area,
            "status": block.status,
            "notes": block.notes,
        },
        "feedback": (
            None
            if feedback is None
            else {
                "focus_rating": feedback.focus_rating,
                "work_rating": feedback.work_rating,
                "missed_reason": feedback.missed_reason,
                "note": feedback.note,
            }
        ),
    }


def session_resolution_view(block: TimeBlock, feedback: SessionFeedback | None) -> ViewReference:
    """The View Reference that puts the session-resolution Pane in the panel."""
    return ViewReference(
        component_id=SESSION_RESOLUTION_COMPONENT_ID,
        title=SESSION_RESOLUTION_TITLE,
        params=build_session_resolution_payload(block, feedback),
    )


class ResolveSessionInput(BaseModel):
    block_id: str = Field(description="Id of the slot/session to resolve.")
    outcome: Literal["done", "missed"] = Field(
        description="Whether the session was completed or missed."
    )
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    missed_reason: MissedReason | None = None
    note: str | None = Field(default=None, max_length=4000)


class ResolveSessionOutput(BaseModel):
    block_id: str
    outcome: str
    summary: str


@typed_runner(ResolveSessionInput)
async def _run_resolve_session(
    context: CapabilityContext, params: ResolveSessionInput
) -> CapabilityResult:
    block = await get_slot(context.db, context.user_id, params.block_id)
    if block is None:
        raise ValueError(f"Session '{params.block_id}' was not found.")
    if block.block_type not in _RESOLVABLE_BLOCK_TYPES:
        raise ValueError(f"Session resolution is not available for {block.block_type} blocks.")
    if block.status not in _RESOLVABLE_STATUSES:
        raise ValueError(f"Session is {block.status} and can no longer be resolved.")

    # Snapshot the pre-resolution status + feedback so the hidden
    # `planner.restore_session` capability can reverse this write.
    prior = await get_session_feedback(context.db, context.user_id, block.id)
    undo = UndoSpec(
        capability="planner.restore_session",
        params={
            "block_id": block.id,
            "status": block.status,
            "had_feedback": prior is not None,
            "focus_rating": prior.focus_rating if prior is not None else None,
            "work_rating": prior.work_rating if prior is not None else None,
            "missed_reason": prior.missed_reason if prior is not None else None,
            "note": prior.note if prior is not None else None,
        },
    )

    if block.status == "planned":
        if params.outcome == "done":
            await mark_session_done(context.db, context.user_id, block)
        else:
            await mark_session_missed(context.db, context.user_id, block)

    existing = prior
    if existing is not None:
        feedback = await update_session_feedback(
            context.db,
            block,
            existing,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            missed_reason=params.missed_reason,
            note=params.note,
        )
    else:
        feedback = await create_session_feedback(
            context.db,
            context.user_id,
            block,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            missed_reason=params.missed_reason,
            note=params.note,
        )

    summary = f"Resolved '{block.title}' as {block.status}."
    output = ResolveSessionOutput(block_id=block.id, outcome=block.status, summary=summary)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, feedback)],
        undo=undo,
    )


resolve_session_capability = Capability(
    name="planner.resolve_session",
    description=(
        "Resolve a focus or task session from its check-in: mark it done or missed, "
        "with ratings, a missed reason, and an optional note. The write applies "
        "immediately and refreshes the session-resolution Pane. Invoked by the "
        "session-resolution View Component rather than the model."
    ),
    input_schema=ResolveSessionInput,
    output_schema=ResolveSessionOutput,
    permission_scope=PermissionScope.write,
    run=_run_resolve_session,
    hidden=True,
)


# --- Slot writes ------------------------------------------------------------
#
# Thin wrappers over the planner domain service's slot CRUD. Every write returns
# an `UndoSpec` pointing at a hidden restore capability (or `planner.delete_slot`
# for a create) so the Conversation can offer a one-click undo (ADR-0001).


class SlotMutationOutput(BaseModel):
    """A slot write's result: the fields the model/UI may act on."""

    block_id: str
    title: str
    starts_at: datetime
    ends_at: datetime | None = None
    block_type: str
    life_area: str
    status: str
    source: str
    effort_category: str | None = None
    notes: str | None = None
    goal_id: str | None = None
    task_ids: list[str] = Field(default_factory=list)


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        # SQLite drops tzinfo, so a naive stored datetime is really UTC.
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()
    if isinstance(value, date_type | time):
        return value.isoformat()
    return value


def _slot_output(block: TimeBlock) -> dict:
    return SlotMutationOutput(
        block_id=block.id,
        title=block.title,
        starts_at=block.starts_at,
        ends_at=block.ends_at,
        block_type=block.block_type,
        life_area=block.life_area,
        status=block.status,
        source=block.source,
        effort_category=block.effort_category,
        notes=block.notes,
        goal_id=block.goal_id,
        task_ids=[task.id for task in block.tasks],
    ).model_dump(mode="json")


async def _load_slot(context: CapabilityContext, block_id: str) -> TimeBlock:
    block = await get_slot(context.db, context.user_id, block_id)
    if block is None:
        raise ValueError(f"Slot '{block_id}' was not found.")
    return block


class CreateSlotInput(BaseModel):
    block_type: BlockType = Field(description="Kind of slot to create.")
    starts_at: datetime = Field(description="Start time (ISO datetime or local time).")
    ends_at: datetime = Field(description="End time (ISO datetime or local time).")
    title: str | None = Field(default=None, max_length=255, description="Optional slot title.")
    life_area: LifeArea | None = Field(default=None, description="'work' or 'personal'.")
    source: SlotSource = Field(default="manual", description="Where the slot came from.")
    effort_category: EffortCategory | None = None
    notes: str | None = Field(default=None, description="Optional slot notes.")
    task_ids: list[str] = Field(default_factory=list, description="Tasks to attach to the slot.")
    goal_id: str | None = Field(default=None, description="Optional goal to link the slot to.")


@typed_runner(CreateSlotInput)
async def _run_create_slot(context: CapabilityContext, params: CreateSlotInput) -> CapabilityResult:
    block = await create_slot(context.db, context.user_id, params.model_dump())
    return CapabilityResult(
        output=_slot_output(block),
        undo=UndoSpec(capability="planner.delete_slot", params={"block_id": block.id}),
    )


create_slot_capability = Capability(
    name="planner.create_slot",
    description=(
        "Create a time slot (focus, task, break, personal, or meeting) on the "
        "user's planner. Optionally attach tasks and a goal. The write applies "
        "immediately and can be undone."
    ),
    input_schema=CreateSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_create_slot,
)


class UpdateSlotInput(BaseModel):
    block_id: str = Field(description="Id of the slot to update.")
    title: str | None = Field(default=None, max_length=255)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    block_type: BlockType | None = None
    life_area: LifeArea | None = None
    effort_category: EffortCategory | None = None
    notes: str | None = None
    task_ids: list[str] | None = Field(default=None, description="Replacement task set.")
    goal_id: str | None = None


# The scalar slot fields a write can restore. `planner.restore_slot` is the
# shared inverse every slot write points at.
_SLOT_RESTORABLE_FIELDS = (
    "title",
    "starts_at",
    "ends_at",
    "block_type",
    "life_area",
    "effort_category",
    "notes",
    "goal_id",
    "status",
    "cancellation_reason",
)


def _slot_snapshot(block: TimeBlock) -> dict:
    params: dict = {"block_id": block.id}
    for field in _SLOT_RESTORABLE_FIELDS:
        params[field] = _jsonable(getattr(block, field))
    params["task_ids"] = [task.id for task in block.tasks]
    return params


@typed_runner(UpdateSlotInput)
async def _run_update_slot(context: CapabilityContext, params: UpdateSlotInput) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    undo = _slot_snapshot(block)
    data = params.model_dump(exclude_unset=True, exclude={"block_id"})
    if not data:
        raise ValueError("No slot fields to update.")
    await update_slot(context.db, context.user_id, block, data)
    return CapabilityResult(
        output=_slot_output(block),
        undo=UndoSpec(capability="planner.restore_slot", params=undo),
    )


update_slot_capability = Capability(
    name="planner.update_slot",
    description=(
        "Update a planner slot's title, time, type, life area, effort category, "
        "notes, goal, or attached tasks. The write applies immediately and can "
        "be undone."
    ),
    input_schema=UpdateSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_slot,
)


class DeleteSlotInput(BaseModel):
    block_id: str = Field(description="Id of the slot to delete.")
    reason: str | None = Field(default=None, max_length=4000, description="Optional reason.")


class DeleteSlotOutput(BaseModel):
    block_id: str
    title: str


@typed_runner(DeleteSlotInput)
async def _run_delete_slot(context: CapabilityContext, params: DeleteSlotInput) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    # Snapshot before the cancel so the undo can restore the prior status.
    undo = UndoSpec(
        capability="planner.restore_slot",
        params={
            "block_id": block.id,
            "status": block.status,
            "cancellation_reason": _jsonable(block.cancellation_reason),
        },
    )
    title = block.title
    await cancel_slot(context.db, context.user_id, block, reason=params.reason)
    return CapabilityResult(
        output=DeleteSlotOutput(block_id=block.id, title=title).model_dump(),
        undo=undo,
    )


delete_slot_capability = Capability(
    name="planner.delete_slot",
    description=(
        "Cancel/delete a planner slot. This is destructive and requires the "
        "user's confirmation before it applies."
    ),
    input_schema=DeleteSlotInput,
    output_schema=DeleteSlotOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_slot,
)


_UNSET = object()


class RestoreSlotInput(BaseModel):
    """Internal inverse: put a slot back into a previously captured state.

    Not offered to the model (``hidden``); only referenced by the UndoSpec of a
    slot write, so the Conversation's undo route can reverse it.
    """

    block_id: str
    title: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    block_type: BlockType | None = None
    life_area: LifeArea | None = None
    effort_category: EffortCategory | None = None
    notes: str | None = None
    goal_id: str | None = None
    status: str | None = None
    cancellation_reason: str | None = None
    task_ids: list[str] | None = None


@typed_runner(RestoreSlotInput)
async def _run_restore_slot(
    context: CapabilityContext, params: RestoreSlotInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    data = params.model_dump(exclude_unset=True, exclude={"block_id"})
    status = data.pop("status", _UNSET)
    cancellation_reason = data.pop("cancellation_reason", _UNSET)
    # `update_slot` rejects an explicit None ends_at (in-progress slots have
    # none), so restore that field directly after the field update.
    ends_at_override = _UNSET
    if data.get("ends_at", _UNSET) is None:
        ends_at_override = None
        data.pop("ends_at", None)

    if data:
        await update_slot(context.db, context.user_id, block, data)
    if ends_at_override is not _UNSET:
        block.ends_at = ends_at_override
    if status is not _UNSET:
        block.status = status
    if cancellation_reason is not _UNSET:
        block.cancellation_reason = cancellation_reason
    await context.db.flush()
    await sync_slot_notifications(context.db, block)
    await context.db.refresh(block)
    return CapabilityResult(output=_slot_output(block))


restore_slot_capability = Capability(
    name="planner.restore_slot",
    description=(
        "Internal: restore a planner slot to a previously captured state. Used "
        "only to undo a slot write and never called directly."
    ),
    input_schema=RestoreSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_slot,
    hidden=True,
)


# --- AI day-plan decisions --------------------------------------------------


async def _record_plan_feedback(
    context: CapabilityContext,
    *,
    action: str,
    date: str,
    block_index: int,
    reason: str | None = None,
) -> None:
    """Log an accept/reject/modify decision for a proposed block (D-05)."""
    await log_llm_call(
        db=context.db,
        user_id=context.user_id,
        action_type="day_plan_feedback",
        input_summary=f"block {block_index} {action}",
        output_data={
            "action": action,
            "block_index": block_index,
            "reason": reason,
            "date": date,
        },
        model_used="user_action",
    )


class AcceptBlockInput(BaseModel):
    date: str = Field(description="The plan's day as YYYY-MM-DD (for feedback logging).")
    block_index: int = Field(ge=0, description="Index of the block in the proposal.")
    block_type: BlockType
    starts_at: datetime
    ends_at: datetime
    life_area: LifeArea | None = None
    effort_category: EffortCategory | None = None
    task_ids: list[str] = Field(default_factory=list)
    title: str | None = Field(default=None, max_length=255)
    goal_id: str | None = None


@typed_runner(AcceptBlockInput)
async def _run_accept_block(
    context: CapabilityContext, params: AcceptBlockInput
) -> CapabilityResult:
    data: dict[str, Any] = {
        "block_type": params.block_type,
        "starts_at": params.starts_at,
        "ends_at": params.ends_at,
        "life_area": params.life_area,
        "source": "ai",
        "effort_category": params.effort_category,
        "task_ids": params.task_ids,
    }
    if params.title is not None:
        data["title"] = params.title
    if params.goal_id is not None:
        data["goal_id"] = params.goal_id

    block = await create_slot(context.db, context.user_id, data)
    await _record_plan_feedback(
        context, action="accept", date=params.date, block_index=params.block_index
    )
    return CapabilityResult(
        output=_slot_output(block),
        undo=UndoSpec(capability="planner.delete_slot", params={"block_id": block.id}),
    )


accept_block_capability = Capability(
    name="planner.accept_block",
    description=(
        "Accept one proposed day-plan block by committing it as a real planner "
        "slot. Apps immediately and can be undone."
    ),
    input_schema=AcceptBlockInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_accept_block,
)


class RejectBlockInput(BaseModel):
    date: str = Field(description="The plan's day as YYYY-MM-DD.")
    block_index: int = Field(ge=0, description="Index of the block in the proposal.")
    reason: str | None = Field(default=None, max_length=1000, description="Optional reason.")


class PlanDecisionOutput(BaseModel):
    action: str
    block_index: int
    date: str


@typed_runner(RejectBlockInput)
async def _run_reject_block(
    context: CapabilityContext, params: RejectBlockInput
) -> CapabilityResult:
    await _record_plan_feedback(
        context,
        action="reject",
        date=params.date,
        block_index=params.block_index,
        reason=params.reason,
    )
    output = PlanDecisionOutput(action="reject", block_index=params.block_index, date=params.date)
    return CapabilityResult(output=output.model_dump(mode="json"))


reject_block_capability = Capability(
    name="planner.reject_block",
    description=(
        "Reject one proposed day-plan block, recording the decision so the "
        "planner learns from it. No slot is created."
    ),
    input_schema=RejectBlockInput,
    output_schema=PlanDecisionOutput,
    permission_scope=PermissionScope.write,
    run=_run_reject_block,
)


# --- Session-resolution undo ------------------------------------------------


class RestoreSessionInput(BaseModel):
    """Internal inverse for `planner.resolve_session` (status + feedback)."""

    block_id: str
    status: str
    had_feedback: bool = False
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    missed_reason: MissedReason | None = None
    note: str | None = Field(default=None, max_length=4000)


class RestoreSessionOutput(BaseModel):
    block_id: str
    status: str


@typed_runner(RestoreSessionInput)
async def _run_restore_session(
    context: CapabilityContext, params: RestoreSessionInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    block.status = params.status

    feedback = await get_session_feedback(context.db, context.user_id, block.id)
    if params.had_feedback:
        if feedback is None:
            feedback = await create_session_feedback(
                context.db,
                context.user_id,
                block,
                focus_rating=params.focus_rating,
                work_rating=params.work_rating,
                missed_reason=params.missed_reason,
                note=params.note,
            )
        else:
            feedback = await update_session_feedback(
                context.db,
                block,
                feedback,
                focus_rating=params.focus_rating,
                work_rating=params.work_rating,
                missed_reason=params.missed_reason,
                note=params.note,
            )
    elif feedback is not None:
        await delete_session_feedback(context.db, feedback)
        feedback = None

    await context.db.flush()
    await sync_slot_notifications(context.db, block)
    await context.db.refresh(block)
    output = RestoreSessionOutput(block_id=block.id, status=block.status)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, feedback)],
    )


restore_session_capability = Capability(
    name="planner.restore_session",
    description=(
        "Internal: restore a session's status and feedback to a previously "
        "captured state. Used only to undo a session resolution."
    ),
    input_schema=RestoreSessionInput,
    output_schema=RestoreSessionOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_session,
    hidden=True,
)
