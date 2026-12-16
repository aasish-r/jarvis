"""The planning Capabilities.

These are thin wrappers over `app.domains.planner.service`: slot create /
update / cancel / delete, completing or uncompleting a block, starting/finishing
a focus session, and resolving a session check-in. Every write returns an
`UndoSpec` pointing at a hidden restore capability (or at `planner.delete_slot`
for a create), so the Conversation can offer a one-click undo (ADR-0001,
ADR-0002).

Two different jobs end a slot (ADR-0064): `planner.cancel_slot` records that it
did not happen (a drop the coach counts), `planner.delete_slot` removes it as if
it never existed. `planner.delete_slot` is destructive and stages a
`PendingAction` whose card names the slot; one slot's delete undoes through the
hidden `planner.restore_deleted_slot`.

There is deliberately no plan-the-day Capability: the board→Planner handoff is
the planner domain's deterministic `POST /api/planner/suggest` read (no LLM).
"""

from datetime import UTC, datetime
from datetime import date as date_type
from typing import Any, Literal
from zoneinfo import ZoneInfo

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
from app.ai.capabilities.views import render
from app.ai.serialization import jsonable, restore_input_model, snapshot
from app.core.time import user_tz
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.planner.schemas import (
    RecurrenceInput,
    RecurrenceOut,
)
from app.domains.planner.service import (
    cancel_slot,
    complete_slot,
    create_session_feedback,
    create_slot,
    delete_slot,
    finish_focus_session,
    get_deleted_slot,
    get_running_focus,
    get_session_feedback,
    get_slot,
    list_slots_for_day,
    log_focus_session,
    restore_deleted_slot,
    restore_session,
    restore_slot,
    start_focus_session,
    uncomplete_slot,
    undo_start_focus,
    update_session_feedback,
    update_slot,
)

_RESOLVABLE_STATUSES = ("planned", "done")
_RESOLVABLE_BLOCK_TYPES = ("focus",)

# Feedback columns a session restore does not put back; the rest are derived.
_SESSION_FEEDBACK_NON_RESTORABLE = frozenset({"time_block_id"})

BlockType = Literal["focus", "meeting"]
LifeArea = Literal["work", "personal"]
EffortCategory = Literal["deep_work", "errand", "admin", "creative", "social", "exercise"]
SlotSource = Literal["manual", "ai"]


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _local_wall_clock(value: datetime | None, tz: ZoneInfo) -> str | None:
    """Render a stored UTC instant as the user's local wall clock.

    This is the one format the planner speaks to the Assistant and the UI: a
    `YYYY-MM-DDTHH:MM` string in the user's zone. The model is told the user's
    local "now" and that tool datetimes are local, so echoing a raw UTC instant
    reads as a wrong answer: a correctly stored 14:53–16:23 IST slot came back
    from `planner.create_slot` as `09:23–10:53`, and the Assistant reported a
    planner failure that had not happened. Writes and reads share this renderer
    so they can never disagree again (ADR-0008).
    """
    if value is None:
        return None
    return _as_utc(value).astimezone(tz).strftime("%Y-%m-%dT%H:%M")


def build_session_resolution_payload(
    block: TimeBlock, feedback: SessionFeedback | None, tz: ZoneInfo
) -> dict[str, Any]:
    """The `planner.sessionResolution` payload.

    Shared by the notification seed and by the resolve action's refreshed view,
    so both render from the same block + feedback shape.
    """
    return {
        "block": {
            "id": block.id,
            "title": block.title,
            "starts_at": _local_wall_clock(block.starts_at, tz),
            "ends_at": _local_wall_clock(block.ends_at, tz),
            "block_type": block.block_type,
            "effort_category": block.effort_category,
            "life_area": block.life_area,
            "status": block.status,
            "notes": block.notes,
            # The check-in screen lists the slot's tasks (mockup C1, #141).
            "tasks": [{"id": task.id, "title": task.title} for task in (block.tasks or [])],
        },
        "feedback": (
            None
            if feedback is None
            else {
                "focus_rating": feedback.focus_rating,
                "work_rating": feedback.work_rating,
                "note": feedback.note,
            }
        ),
    }


def session_resolution_view(
    block: TimeBlock, feedback: SessionFeedback | None, tz: ZoneInfo
) -> ViewReference:
    """The View Reference that puts the session-resolution Pane in the panel."""
    return render(
        "planner.sessionResolution",
        params=build_session_resolution_payload(block, feedback, tz),
    )


def day_calendar_view(day: date_type) -> ViewReference:
    """The View Reference for the grid-only day pane on a given local day."""
    return render("planner.dayCalendar", params={"date": day.isoformat()})


def _local_day(block: TimeBlock, tz: ZoneInfo) -> date_type:
    """The user-local date a stored slot starts on."""
    return _as_utc(block.starts_at).astimezone(tz).date()


class ResolveSessionInput(BaseModel):
    block_id: str = Field(description="Id of the slot/session to complete.")
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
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
    feedback_state = (
        snapshot(prior, exclude=_SESSION_FEEDBACK_NON_RESTORABLE) if prior is not None else {}
    )
    undo = UndoSpec(
        capability="planner.restore_session",
        params={
            "block_id": block.id,
            "status": block.status,
            "had_feedback": prior is not None,
            **feedback_state,
        },
    )

    if block.status == "planned":
        await complete_slot(context.db, context.user_id, block)

    existing = prior
    if existing is not None:
        feedback = await update_session_feedback(
            context.db,
            block,
            existing,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            note=params.note,
        )
    else:
        feedback = await create_session_feedback(
            context.db,
            context.user_id,
            block,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            note=params.note,
        )

    summary = f"Resolved '{block.title}' as {block.status}."
    output = ResolveSessionOutput(block_id=block.id, outcome=block.status, summary=summary)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, feedback, tz)],
        undo=undo,
    )


resolve_session_capability = Capability(
    name="planner.resolve_session",
    description=(
        "Complete a focus session from its check-in: mark it done with "
        "ratings and an optional note. The write applies immediately and refreshes "
        "the session-resolution Pane. Invoked by the session-resolution View "
        "Component rather than the model."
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
    """A slot write's result: the fields the model/UI may act on.

    `starts_at` / `ends_at` are the user's local wall clock (`YYYY-MM-DDTHH:MM`),
    the same rendering `planner.show_day` returns — never the stored UTC instant,
    which the model (told that tool datetimes are local) would read as wrong.
    """

    block_id: str
    title: str
    starts_at: str
    ends_at: str | None = None
    block_type: str
    life_area: str
    status: str
    source: str
    effort_category: str | None = None
    notes: str | None = None
    goal_id: str | None = None
    series_id: str | None = None
    recurrence: RecurrenceOut | None = None
    task_ids: list[str] = Field(default_factory=list)


def _slot_output(block: TimeBlock, tz: ZoneInfo) -> dict:
    return SlotMutationOutput(
        block_id=block.id,
        title=block.title,
        starts_at=_local_wall_clock(block.starts_at, tz) or "",
        ends_at=_local_wall_clock(block.ends_at, tz),
        block_type=block.block_type,
        life_area=block.life_area,
        status=block.status,
        source=block.source,
        effort_category=block.effort_category,
        notes=block.notes,
        goal_id=block.goal_id,
        series_id=block.series_id,
        recurrence=block.recurrence,
        task_ids=[task.id for task in block.tasks],
    ).model_dump(mode="json")


class CompleteSlotOutput(BaseModel):
    """A completion: the slot (local clock) plus the witness summary and counts."""

    slot: SlotMutationOutput
    summary: str
    done_today: int
    planned_today: int
    milestone: str | None = None


async def _load_slot(context: CapabilityContext, block_id: str) -> TimeBlock:
    block = await get_slot(context.db, context.user_id, block_id)
    if block is None:
        raise ValueError(f"Slot '{block_id}' was not found.")
    return block


class CreateSlotInput(BaseModel):
    block_type: BlockType = Field(description="Kind of slot to create.")
    starts_at: datetime = Field(description="Start time (local).")
    ends_at: datetime = Field(description="End time (local).")
    title: str | None = Field(default=None, max_length=255, description="Optional slot title.")
    life_area: LifeArea | None = Field(default=None, description="'work' or 'personal'.")
    source: SlotSource = Field(default="manual", description="Where the slot came from.")
    effort_category: EffortCategory | None = None
    notes: str | None = Field(default=None, description="Optional slot notes.")
    task_ids: list[str] = Field(default_factory=list, description="Tasks to attach.")
    goal_id: str | None = Field(default=None, description="Optional goal to link.")
    recurrence: RecurrenceInput | None = Field(
        default=None,
        description="Optional repeat rule; a new repeating slot starts without tasks.",
    )


@typed_runner(CreateSlotInput)
async def _run_create_slot(context: CapabilityContext, params: CreateSlotInput) -> CapabilityResult:
    block = await create_slot(context.db, context.user_id, params.model_dump())
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz),
        views=[day_calendar_view(_local_day(block, tz))],
        # Undoing a create removes what it made: a repeating slot's whole series.
        undo=UndoSpec(
            capability="planner.delete_slot",
            params={"block_id": block.id, "scope": "all" if block.series_id else "this"},
        ),
    )


create_slot_capability = Capability(
    name="planner.create_slot",
    label="Add slot",
    memory_domain="planning",
    description=(
        "Plan a slot (focus or meeting) at a start/end, with optional tasks or "
        "goal. Not for focus happening now (planner__start_focus) or already "
        "done (planner__finish_focus). Applies immediately; undoable."
    ),
    input_schema=CreateSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    core=True,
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
    recurrence: RecurrenceInput | None = Field(
        default=None, description="New repeat rule for a series."
    )
    scope: Literal["this", "following", "all"] | None = Field(
        default=None, description="this, following, or all occurrences."
    )
    clear_recurrence: bool = Field(default=False, description="Detach from the series.")
    occurrence_date: date_type | None = Field(
        default=None, description="Occurrence date (YYYY-MM-DD)."
    )


# The slot columns a write cannot restore, declared once. The restorable set is
# derived from the model; `planner.restore_slot` is the shared inverse every
# slot write points at. A delete has its own inverse
# (`planner.restore_deleted_slot`), so its marker never rides a snapshot.
_SLOT_NON_RESTORABLE = frozenset({"source", "snooze_count", "status_before_delete"})


def _slot_snapshot(block: TimeBlock) -> dict:
    params = snapshot(block, exclude=_SLOT_NON_RESTORABLE)
    params["block_id"] = block.id
    params["task_ids"] = [task.id for task in block.tasks]
    return params


@typed_runner(UpdateSlotInput)
async def _run_update_slot(context: CapabilityContext, params: UpdateSlotInput) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    undo = _slot_snapshot(block)
    data = params.model_dump(exclude_unset=True, exclude={"block_id"})
    if not data:
        raise ValueError("No slot fields to update.")
    block = await update_slot(context.db, context.user_id, block, data)
    await context.db.refresh(block)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz),
        views=[day_calendar_view(_local_day(block, tz))],
        undo=UndoSpec(capability="planner.restore_slot", params=undo),
    )


update_slot_capability = Capability(
    name="planner.update_slot",
    label="Edit slot",
    memory_domain="planning",
    description=(
        "Update a slot — attach, add, or remove tasks on a running focus session "
        "— plus its title, time, type, life area, effort, notes, goal. Scope: "
        "this/following/all. For a task search 'update task'. Applies immediately; "
        "undoable."
    ),
    input_schema=UpdateSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_slot,
)


class DeleteSlotInput(BaseModel):
    block_id: str = Field(description="Id of the slot or focus session to delete.")
    scope: Literal["this", "following", "all"] | None = Field(
        default=None,
        description="For a repeating slot: this (default), following, or all occurrences.",
    )


class DeleteSlotOutput(BaseModel):
    block_id: str
    title: str
    scope: str
    # The status the slot had before it was deleted (e.g. done for a logged session).
    was: str


def _delete_window(block: TimeBlock, tz: ZoneInfo) -> str:
    """'Mon 14 Dec, 16:31–16:49' — the local day and clock the card names."""
    start = _as_utc(block.starts_at).astimezone(tz)
    window = f"{start.strftime('%a %d %b')}, {start.strftime('%H:%M')}"
    if block.ends_at is not None:
        window += f"\u2013{_as_utc(block.ends_at).astimezone(tz).strftime('%H:%M')}"
    return window


def _delete_summary(block: TimeBlock, scope: str, tz: ZoneInfo) -> str:
    """The confirmation copy: which slot, when, and what a series scope also does."""
    kind = "focus session" if block.block_type == "focus" else "slot"
    if block.status == "in_progress":
        kind = "running focus session"
    what = f"Delete the {kind} '{block.title}' ({_delete_window(block, tz)})"
    if scope == "following":
        return f"{what} and every later occurrence; the repeat stops there"
    if scope == "all":
        return f"{what} and the whole repeat; earlier occurrences stay in your history"
    return f"{what}; it disappears from your day, focus stats and momentum"


@typed_previewer(DeleteSlotInput)
async def _preview_delete_slot(
    context: CapabilityContext, params: DeleteSlotInput
) -> CapabilityPreview:
    block = await get_slot(context.db, context.user_id, params.block_id)
    if block is None:
        # Already gone: say so instead of staging a card for a no-op.
        return CapabilityPreview(
            summary="That slot no longer exists, so there is nothing to delete.",
            stage=False,
        )
    tz = await user_tz(context.db, context.user_id)
    return CapabilityPreview(
        summary=_delete_summary(block, params.scope or "this", tz),
        items=[ConfirmationItem(id=block.id, label=block.title)],
    )


@typed_runner(DeleteSlotInput)
async def _run_delete_slot(context: CapabilityContext, params: DeleteSlotInput) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    scope = params.scope or "this"
    tz = await user_tz(context.db, context.user_id)
    day = _local_day(block, tz)
    was = block.status
    await delete_slot(context.db, context.user_id, block, scope=scope)
    # One slot comes back whole on Undo. A series scope also ends or removes the
    # repeat, which has no faithful inverse, so it offers none (the card says so).
    undo = (
        UndoSpec(capability="planner.restore_deleted_slot", params={"block_id": block.id})
        if scope == "this"
        else None
    )
    return CapabilityResult(
        output=DeleteSlotOutput(
            block_id=block.id, title=block.title, scope=scope, was=was
        ).model_dump(),
        views=[day_calendar_view(day)],
        undo=undo,
    )


delete_slot_capability = Capability(
    name="planner.delete_slot",
    label="Delete slot",
    description=(
        "Delete (remove) a slot, block or focus session outright, as if it never "
        "existed: any status, including a done focus session logged by mistake or "
        "the running one. It disappears from the day, focus stats, momentum and the "
        "coach. For 'remove it', 'delete it', 'that was a mistake'. If it just "
        "didn't happen (skipped, dropped), search 'cancel slot' instead. Scope "
        "following/all also ends a repeat. Destructive: requires confirmation; one "
        "slot is undoable."
    ),
    input_schema=DeleteSlotInput,
    output_schema=DeleteSlotOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_slot,
    preview=_preview_delete_slot,
)


class RestoreDeletedSlotInput(BaseModel):
    block_id: str = Field(description="Id of the deleted slot to bring back.")


@typed_runner(RestoreDeletedSlotInput)
async def _run_restore_deleted_slot(
    context: CapabilityContext, params: RestoreDeletedSlotInput
) -> CapabilityResult:
    block = await get_deleted_slot(context.db, context.user_id, params.block_id)
    if block is None:
        # Already back (a second Undo) is the stated outcome; unknown is an error.
        block = await _load_slot(context, params.block_id)
    else:
        block = await restore_deleted_slot(context.db, context.user_id, block)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz), views=[day_calendar_view(_local_day(block, tz))]
    )


restore_deleted_slot_capability = Capability(
    name="planner.restore_deleted_slot",
    description=(
        "Internal: bring back a deleted planner slot with the status it had. Used "
        "only to undo planner.delete_slot and never called directly."
    ),
    input_schema=RestoreDeletedSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_deleted_slot,
    hidden=True,
)


class CancelSlotInput(BaseModel):
    block_id: str = Field(description="Id of the planned slot that won't or didn't happen.")
    reason: str | None = Field(
        default=None, max_length=4000, description="Why, in the user's words; optional."
    )


@typed_runner(CancelSlotInput)
async def _run_cancel_slot(context: CapabilityContext, params: CancelSlotInput) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    if block.status != "planned":
        raise ValueError(
            f"That slot is {block.status}; only a planned slot can be dropped. To remove "
            "it entirely, search 'delete slot'."
        )
    undo = UndoSpec(
        capability="planner.restore_slot",
        params={
            "block_id": block.id,
            "status": block.status,
            "cancellation_reason": jsonable(block.cancellation_reason),
        },
    )
    block = await cancel_slot(context.db, context.user_id, block, reason=params.reason)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz),
        views=[day_calendar_view(_local_day(block, tz))],
        undo=undo,
    )


cancel_slot_capability = Capability(
    name="planner.cancel_slot",
    label="Drop slot",
    description=(
        "Drop (cancel, skip) a planned slot that won't or didn't happen, with an "
        "optional reason; it stays in the day's record as dropped. To delete one "
        "as if it never existed, search 'delete slot'. Applies immediately; "
        "undoable."
    ),
    input_schema=CancelSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_cancel_slot,
)


# Internal inverse: put a slot back into a previously captured state. Not
# offered to the model (hidden); only referenced by a slot write's UndoSpec.
RestoreSlotInput = restore_input_model(
    TimeBlock,
    id_field="block_id",
    name="RestoreSlotInput",
    exclude=_SLOT_NON_RESTORABLE,
    extra_fields={"task_ids": (list[str] | None, None)},
)


@typed_runner(RestoreSlotInput)
async def _run_restore_slot(
    context: CapabilityContext, params: RestoreSlotInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    data = params.model_dump(exclude_unset=True, exclude={"block_id"})
    block = await restore_slot(context.db, context.user_id, block, data)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz), views=[day_calendar_view(_local_day(block, tz))]
    )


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


# --- Session-resolution undo ------------------------------------------------


# Internal inverse for `planner.resolve_session` (status + feedback).
RestoreSessionInput = restore_input_model(
    SessionFeedback,
    id_field="block_id",
    name="RestoreSessionInput",
    exclude=_SESSION_FEEDBACK_NON_RESTORABLE,
    extra_fields={"status": (str, ...), "had_feedback": (bool, False)},
)


class RestoreSessionOutput(BaseModel):
    block_id: str
    status: str


@typed_runner(RestoreSessionInput)
async def _run_restore_session(
    context: CapabilityContext, params: RestoreSessionInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    block, feedback = await restore_session(
        context.db,
        context.user_id,
        block,
        status=params.status,
        had_feedback=params.had_feedback,
        feedback={
            "focus_rating": params.focus_rating,
            "work_rating": params.work_rating,
            "note": params.note,
        },
    )
    output = RestoreSessionOutput(block_id=block.id, status=block.status)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, feedback, tz)],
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


# --- Day calendar + completion + focus --------------------------------------


class ShowDayInput(BaseModel):
    date: str | None = Field(
        default=None, description="Day (YYYY-MM-DD); defaults to the user's today."
    )


class ShowDaySlot(BaseModel):
    """A slot on the shown day, in the user's local time.

    The Assistant needs `block_id` to act on a slot the user names loosely
    ("that meeting", "it"), so the read surfaces the day's slots directly
    instead of leaving them only in the rendered View Reference.
    """

    block_id: str
    title: str
    starts_at: str
    ends_at: str | None = None
    status: str
    block_type: str


class RunningFocusOut(BaseModel):
    """The user's running focus session (the one `in_progress` block), local clock."""

    block_id: str
    title: str
    started_at: str
    elapsed_minutes: int
    planned_end: str | None = None
    task_ids: list[str] = Field(default_factory=list)


class ShowDayOutput(BaseModel):
    date: str
    # The focus session running right now, whichever day is shown; null when none
    # is. Answers "is a focus session running?" / "how long have I been focusing?".
    running_focus: RunningFocusOut | None = None
    slots: list[ShowDaySlot] = Field(default_factory=list)


@typed_runner(ShowDayInput)
async def _run_show_day(context: CapabilityContext, params: ShowDayInput) -> CapabilityResult:
    if params.date is not None:
        try:
            day = date_type.fromisoformat(params.date)
        except ValueError as exc:
            raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc
    else:
        day = context.today
    blocks = await list_slots_for_day(context.db, context.user_id, day)
    tz = await user_tz(context.db, context.user_id)

    running = await get_running_focus(context.db, context.user_id)
    running_out = None
    if running is not None:
        await context.db.refresh(running, ["tasks"])
        started = running.starts_at.replace(tzinfo=UTC)
        running_out = RunningFocusOut(
            block_id=running.id,
            title=running.title,
            started_at=_local_wall_clock(running.starts_at, tz) or "",
            elapsed_minutes=max(0, int((datetime.now(UTC) - started).total_seconds() // 60)),
            planned_end=_local_wall_clock(running.ends_at, tz),
            task_ids=[task.id for task in running.tasks],
        )

    output = ShowDayOutput(
        date=day.isoformat(),
        running_focus=running_out,
        slots=[
            ShowDaySlot(
                block_id=block.id,
                title=block.title,
                starts_at=_local_wall_clock(block.starts_at, tz) or "",
                ends_at=_local_wall_clock(block.ends_at, tz),
                status=block.status,
                block_type=block.block_type,
            )
            for block in blocks
        ],
    )
    return CapabilityResult(output=output.model_dump(mode="json"), views=[day_calendar_view(day)])


show_day_capability = Capability(
    name="planner.show_day",
    memory_domain="planning",
    description=(
        "Show the user's day: the day grid plus each slot's block_id. Use to see "
        "the schedule and to resolve a slot named loosely ('that meeting', 'it') "
        "before changing it. Its running_focus answers 'am I focusing?' and how "
        "long (null: none; only status 'in_progress' is live, 'planned' is not)."
    ),
    input_schema=ShowDayInput,
    output_schema=ShowDayOutput,
    permission_scope=PermissionScope.read,
    core=True,
    run=_run_show_day,
)


class CompleteSlotInput(BaseModel):
    block_id: str = Field(description="Id of the planned slot to complete.")


@typed_runner(CompleteSlotInput)
async def _run_complete_slot(
    context: CapabilityContext, params: CompleteSlotInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    result = await complete_slot(context.db, context.user_id, block)
    tz = await user_tz(context.db, context.user_id)
    output = CompleteSlotOutput(
        slot=SlotMutationOutput.model_validate(_slot_output(result.slot, tz)),
        summary=result.summary,
        done_today=result.done_today,
        planned_today=result.planned_today,
        milestone=result.milestone,
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[day_calendar_view(_local_day(result.slot, tz))],
        undo=UndoSpec(
            capability="planner.restore_slot",
            params={"block_id": block.id, "status": "planned"},
        ),
    )


complete_slot_capability = Capability(
    name="planner.complete_slot",
    label="Complete slot",
    description=(
        "Mark any planned slot done ('I finished that block'). For a task use "
        "tasks__complete. Applies immediately; undoable."
    ),
    input_schema=CompleteSlotInput,
    output_schema=CompleteSlotOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_complete_slot,
)


class UncompleteSlotInput(BaseModel):
    block_id: str = Field(description="Id of the completed slot to reopen.")


@typed_runner(UncompleteSlotInput)
async def _run_uncomplete_slot(
    context: CapabilityContext, params: UncompleteSlotInput
) -> CapabilityResult:
    block = await _load_slot(context, params.block_id)
    block = await uncomplete_slot(context.db, context.user_id, block)
    tz = await user_tz(context.db, context.user_id)
    return CapabilityResult(
        output=_slot_output(block, tz),
        views=[day_calendar_view(_local_day(block, tz))],
        undo=UndoSpec(
            capability="planner.restore_slot",
            params={"block_id": block.id, "status": "done"},
        ),
    )


uncomplete_slot_capability = Capability(
    name="planner.uncomplete_slot",
    label="Reopen slot",
    description=(
        "Reopen a done slot, returning it to planned; only done slots can be "
        "reopened. Applies immediately; undoable."
    ),
    input_schema=UncompleteSlotInput,
    output_schema=SlotMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_uncomplete_slot,
)


class StartFocusInput(BaseModel):
    task_ids: list[str] = Field(default_factory=list, description="Tasks to attach.")
    duration_minutes: int | None = Field(
        default=None,
        ge=1,
        le=1440,
        description="Length asked for ('25 minute focus'); omit for open-ended.",
    )
    started_at: datetime | None = Field(
        default=None, description="Local start if it began earlier; omit for now."
    )
    title: str | None = Field(
        default=None,
        max_length=255,
        description="What it is on when no open task matches ('on Jarvis' → 'Jarvis').",
    )
    life_area: LifeArea | None = None


class StartFocusOutput(BaseModel):
    """A started focus session, its clock reported in the user's local time."""

    block_id: str
    started_at: str
    # Planned end when started with a length; empty for an open-ended session.
    ends_at: str = ""
    already_running: bool
    task_ids: list[str] = Field(default_factory=list)


@typed_runner(StartFocusInput)
async def _run_start_focus(context: CapabilityContext, params: StartFocusInput) -> CapabilityResult:
    # A new session is undone by deleting it; adding tasks to a session that is
    # already running is undone by restoring that session's previous task set.
    running_before = await get_running_focus(context.db, context.user_id)
    undo: UndoSpec | None = None
    if running_before is not None and params.task_ids:
        await context.db.refresh(running_before, ["tasks"])
        undo = UndoSpec(capability="planner.restore_slot", params=_slot_snapshot(running_before))
    block, created = await start_focus_session(
        context.db,
        context.user_id,
        task_ids=params.task_ids,
        duration_minutes=params.duration_minutes,
        started_at=params.started_at,
        title=params.title,
        life_area=params.life_area,
    )
    tz = await user_tz(context.db, context.user_id)
    output = StartFocusOutput(
        block_id=block.id,
        started_at=_local_wall_clock(block.starts_at, tz) or "",
        ends_at=_local_wall_clock(block.ends_at, tz) or "",
        already_running=not created,
        task_ids=[task.id for task in block.tasks],
    )
    if not created and params.task_ids and undo is None:
        # A concurrent writer started the session between our pre-read and the
        # call. The best restore available is that session's set without the ids
        # this call asked to add (the ones that were not already linked).
        requested = set(params.task_ids)
        undo = UndoSpec(
            capability="planner.restore_slot",
            params={
                "block_id": block.id,
                "status": "in_progress",
                "ends_at": None,
                "task_ids": [task.id for task in block.tasks if task.id not in requested],
            },
        )
    if created:
        undo = UndoSpec(capability="planner.undo_focus_start", params={"block_id": block.id})
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[day_calendar_view(_local_day(block, tz))],
        undo=undo,
    )


start_focus_capability = Capability(
    name="planner.start_focus",
    label="Start focus session",
    description=(
        "Start focusing now (present tense: 'start a work focus session', "
        "'focus for 25 min', 'started at 11:45, still going'). title/task_ids "
        "say what it is on; tasks add to a running one. Over: "
        "planner__finish_focus; later: planner__create_slot; a task: search "
        "'start task'. Applies immediately; undoable."
    ),
    input_schema=StartFocusInput,
    output_schema=StartFocusOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_start_focus,
)


class FinishFocusInput(BaseModel):
    block_id: str | None = Field(
        default=None, description="Running or planned focus block it was; omit to match."
    )
    duration_minutes: int | None = Field(
        default=None, ge=1, le=1440, description="Minutes; alone, it ended now."
    )
    starts_at: datetime | None = Field(default=None, description="Local start, if given.")
    ends_at: datetime | None = Field(default=None, description="Local end, if given.")
    title: str | None = Field(
        default=None,
        max_length=255,
        description="What it is on when no open task matches ('on Jarvis' → 'Jarvis').",
    )
    life_area: LifeArea | None = None
    task_ids: list[str] = Field(default_factory=list)


class FinishFocusOutput(BaseModel):
    """A finished focus session, its clock reported in the user's local time."""

    block_id: str
    title: str
    life_area: str
    started_at: str
    ended_at: str
    elapsed_minutes: int
    summary: str


def _finished_output(block: TimeBlock, tz: ZoneInfo, summary: str) -> FinishFocusOutput:
    started_at = _as_utc(block.starts_at)
    ended_at = _as_utc(block.ends_at) if block.ends_at is not None else started_at
    return FinishFocusOutput(
        block_id=block.id,
        title=block.title,
        life_area=block.life_area,
        started_at=_local_wall_clock(started_at, tz) or "",
        ended_at=_local_wall_clock(ended_at, tz) or "",
        elapsed_minutes=max(0, int((ended_at - started_at).total_seconds() // 60)),
        summary=summary,
    )


def _span(block: TimeBlock, tz: ZoneInfo) -> str:
    start = _as_utc(block.starts_at).astimezone(tz)
    end = _as_utc(block.ends_at or block.starts_at).astimezone(tz)
    return f"{start:%H:%M}–{end:%H:%M}"


async def _record_finished_focus(
    context: CapabilityContext, params: FinishFocusInput
) -> CapabilityResult:
    """Focus the user reports with a length or times: one done block (ADR-0065)."""
    logged = await log_focus_session(
        context.db,
        context.user_id,
        params.model_dump(exclude={"block_id"}),
        block_id=params.block_id,
    )
    block = logged.block
    tz = await user_tz(context.db, context.user_id)
    output = _finished_output(block, tz, "")
    output.summary = f"Logged {output.elapsed_minutes} min of focus ({_span(block, tz)}) as done."
    if logged.absorbed is not None and logged.prior is not None:
        prior = logged.prior
        since = _as_utc(prior["starts_at"]).astimezone(tz)
        if logged.absorbed == "running":
            output.summary += f" This closed the session that was running since {since:%H:%M}."
        else:
            until = _as_utc(prior["ends_at"]).astimezone(tz)
            output.summary += (
                f" This completed your planned slot '{prior['title']}' "
                f"({since:%H:%M}–{until:%H:%M})."
            )
            if logged.completion is not None:
                output.summary += f" {logged.completion.summary}"
        # Undo puts the absorbed block back exactly as it was.
        undo = UndoSpec(
            capability="planner.restore_slot",
            params={"block_id": block.id, **{key: jsonable(v) for key, v in prior.items()}},
        )
    else:
        undo = UndoSpec(capability="planner.delete_slot", params={"block_id": block.id})
    if logged.still_running is not None:
        since = _as_utc(logged.still_running.starts_at).astimezone(tz)
        output.summary += (
            f" The session started at {since:%H:%M} is a different one and is still running."
        )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, None, tz)],
        undo=undo,
    )


@typed_runner(FinishFocusInput)
async def _run_finish_focus(
    context: CapabilityContext, params: FinishFocusInput
) -> CapabilityResult:
    window = (params.duration_minutes, params.starts_at, params.ends_at)
    if any(value is not None for value in window):
        return await _record_finished_focus(context, params)
    if params.block_id is not None:
        block = await _load_slot(context, params.block_id)
    else:
        # The one running-session lookup; a running non-focus block is not a
        # focus session, so it must never be ended from here.
        block = await get_running_focus(context.db, context.user_id)
        if block is None or block.block_type != "focus":
            raise ValueError(
                "No focus session is running. To record focus the user already did, "
                "pass duration_minutes (alone, it ended now) or starts_at."
            )
    # Check before any write: a failed call must not leave a rename behind.
    if block.status != "in_progress" or block.block_type != "focus":
        raise ValueError(
            f"'{block.title}' is not a running focus session. To record it as done, "
            "pass its block_id with duration_minutes or starts_at/ends_at; to tick a "
            "planned slot as planned, use planner__complete_slot."
        )
    # A session started with a length keeps that planned end; undo restores it.
    undo_params: dict = {
        "block_id": block.id,
        "status": "in_progress",
        "ends_at": jsonable(block.ends_at),
    }
    content = params.model_dump(include={"title", "life_area"}, exclude_none=True)
    if content or params.task_ids:
        # "I'm done, it was the report": name the session as it closes.
        await context.db.refresh(block, ["tasks"])
        undo_params = {**_slot_snapshot(block), "status": "in_progress"}
        if params.task_ids:
            content["task_ids"] = [task.id for task in block.tasks] + params.task_ids
        await update_slot(context.db, context.user_id, block, content)
    finished = await finish_focus_session(context.db, context.user_id, block)
    # Report the times in the user's own timezone so the Assistant doesn't quote
    # the raw UTC clock back at them; the fields and the summary agree.
    tz = await user_tz(context.db, context.user_id)
    output = _finished_output(finished, tz, "")
    output.summary = (
        f"Focus ended — {output.elapsed_minutes} min ({_span(finished, tz)})."
        if output.elapsed_minutes > 0
        else "Focus ended — under a minute logged."
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(finished, None, tz)],
        undo=UndoSpec(capability="planner.restore_slot", params=undo_params),
    )


finish_focus_capability = Capability(
    name="planner.finish_focus",
    label="Finish focus session",
    description=(
        "End the running focus session, or record focus already done (past "
        "tense). No times: end the running one now ('stop', 'I'm done'). A "
        "length or times: record it ('just finished 30 "
        "mins on this', 'focused 1 hour on work', 'worked 45 mins from 10:15'); "
        "a length alone ended now, never ask the start. An overlapping running "
        "session or planned focus slot becomes it. title/task_ids say what it was on. Report the "
        "summary. Applies immediately; undoable."
    ),
    input_schema=FinishFocusInput,
    output_schema=FinishFocusOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_finish_focus,
)


class UndoFocusStartInput(BaseModel):
    block_id: str


class UndoFocusStartOutput(BaseModel):
    block_id: str


@typed_runner(UndoFocusStartInput)
async def _run_undo_focus_start(
    context: CapabilityContext, params: UndoFocusStartInput
) -> CapabilityResult:
    await undo_start_focus(context.db, context.user_id, params.block_id)
    output = UndoFocusStartOutput(block_id=params.block_id)
    return CapabilityResult(output=output.model_dump(mode="json"))


undo_focus_start_capability = Capability(
    name="planner.undo_focus_start",
    description=(
        "Internal: cancel a focus session that was just started. Used only to "
        "undo planner.start_focus and never called directly."
    ),
    input_schema=UndoFocusStartInput,
    output_schema=UndoFocusStartOutput,
    permission_scope=PermissionScope.write,
    run=_run_undo_focus_start,
    hidden=True,
)
