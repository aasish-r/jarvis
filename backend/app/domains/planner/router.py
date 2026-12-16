"""Planner domain router — slot CRUD + compute_day endpoint (D-28).

Mounts at /api/planner. All endpoints require JWT auth.
"""

import logging
from datetime import date as date_type
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user, get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.core.time import today, user_tz
from app.domains.planner.compute_day import compute_day
from app.domains.planner.owner_acts import record_focus_act
from app.domains.planner.schemas import (
    CompletionOut,
    DayPlan,
    DeviceTaskCreateRequest,
    DeviceTaskOut,
    DeviceTasksOut,
    DeviceTodaySlotOut,
    MomentumOut,
    SessionFeedbackCreate,
    SessionFeedbackOut,
    SessionFeedbackUpdate,
    SlotCancelRequest,
    SlotCreateRequest,
    SlotUpdateRequest,
    SnoozeOut,
    SuggestedPlanOut,
    SuggestedPlanRequest,
    TimeBlockOut,
)
from app.domains.planner.service import (
    cancel_slot,
    complete_slot,
    create_session_feedback,
    create_slot,
    delete_session_feedback,
    delete_slot,
    end_series_from,
    finish_focus_session,
    get_deleted_slot,
    get_session_feedback,
    get_slot,
    list_due_tasks,
    list_slots_for_day,
    momentum,
    restore_deleted_slot,
    save_feedback_lesson,
    snooze_slot,
    start_focus_session,
    uncomplete_slot,
    update_session_feedback,
    update_slot,
)
from app.domains.planner.suggest import build_suggested_plan
from app.domains.tasks import creation
from app.domains.tasks.models import Task
from app.domains.tasks.quota import quota_statuses
from app.domains.tasks.schemas import QuotaCard
from app.domains.tasks.service import (
    DuplicateQuotaLogError,
    get_owned_series,
    get_task,
    log_quota_occurrence,
)
from app.domains.tasks.whiteboard import read_whiteboard
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/planner", tags=["planner"])


async def _slot_out(db: AsyncSession, user_id: str, block) -> TimeBlockOut:
    slot = TimeBlockOut.model_validate(block)
    tz = await user_tz(db, user_id)
    return slot.model_copy(
        update={
            "starts_at": slot.starts_at.astimezone(tz),
            "ends_at": slot.ends_at.astimezone(tz) if slot.ends_at else None,
        }
    )


@router.get("/day", response_model=DayPlan)
async def get_day_plan(
    date: str | None = Query(default=None, description="YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the full DayPlan for the given date (or user's today if omitted)."""
    if date is not None:
        try:
            d = date_type.fromisoformat(date)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD.",
            ) from e
    else:
        d = await today(db, current_user.id)

    return await compute_day(db, current_user.id, d)


@router.post("/suggest", response_model=SuggestedPlanOut)
async def suggest_plan_route(
    req: SuggestedPlanRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deterministic suggested times for the board handoff (read-only, no LLM).

    The web Planner renders the blocks as grey ghost blocks and lets the user
    accept them one by one; this route writes no slot, notification, or audit
    row. An empty candidate set is a valid day with nothing to suggest (200 with
    empty lists), never an error.
    """
    if req.date is not None:
        try:
            d = date_type.fromisoformat(req.date)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD.",
            ) from e
    else:
        d = await today(db, current_user.id)

    try:
        return await build_suggested_plan(db, current_user.id, d, req.task_ids)
    except LookupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/focus-sessions/start", response_model=TimeBlockOut)
async def start_focus_session_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block, created = await start_focus_session(db, current_user.id)
    if created:
        await record_focus_act(db, current_user.id, block, "started")
    await db.commit()
    payload = (await _slot_out(db, current_user.id, block)).model_dump(mode="json")
    if not created:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=payload)
    return payload


@router.post("/focus-sessions/{slot_id}/finish", response_model=TimeBlockOut)
async def finish_focus_session_route(
    slot_id: str,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await finish_focus_session(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await record_focus_act(db, current_user.id, updated, "finished")
    await db.commit()
    return await _slot_out(db, current_user.id, updated)


@router.post("/slots", response_model=TimeBlockOut)
async def create_slot_route(
    req: SlotCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        block = await create_slot(db, current_user.id, req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _slot_out(db, current_user.id, block)


@router.patch("/slots/{slot_id}", response_model=TimeBlockOut)
async def update_slot_route(
    slot_id: str,
    req: SlotUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    data = req.model_dump(exclude_unset=True)
    try:
        updated = await update_slot(db, current_user.id, block, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _slot_out(db, current_user.id, updated)


@router.delete("/slots/{slot_id}")
async def delete_slot_route(
    slot_id: str,
    scope: Literal["this", "following", "all"] = Query(default="this"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a slot of any status, as if it never existed (ADR-0064).

    Not the cancel gesture (``POST /slots/{id}/cancel`` records a drop): the
    slot leaves the day, coaching, focus trends and momentum. ``scope`` is
    ``this`` (undo with ``POST /slots/{id}/restore``), ``following`` or ``all``
    for a series occurrence; a series scope on a one-off slot is ``409``.
    """
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        await delete_slot(db, current_user.id, block, scope=scope)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await record_focus_act(db, current_user.id, block, "deleted")
    await db.commit()
    return {"ok": True}


@router.post("/slots/{slot_id}/restore", response_model=TimeBlockOut)
async def restore_slot_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Undo a delete: the slot comes back with the status it had.

    ``404`` unless the slot is the owner's and deleted; ``409`` when it was the
    running focus session and another session has started since.
    """
    block = await get_deleted_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        restored = await restore_deleted_slot(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await record_focus_act(db, current_user.id, restored, "restored")
    await db.commit()
    return await _slot_out(db, current_user.id, restored)


@router.post("/slots/{slot_id}/complete", response_model=CompletionOut)
async def complete_slot_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        result = await complete_slot(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return CompletionOut(
        slot=await _slot_out(db, current_user.id, result.slot),
        summary=result.summary,
        done_today=result.done_today,
        planned_today=result.planned_today,
        milestone=result.milestone,
    )


@router.post("/slots/{slot_id}/uncomplete", response_model=TimeBlockOut)
async def uncomplete_slot_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        reopened = await uncomplete_slot(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return await _slot_out(db, current_user.id, reopened)


@router.get("/momentum", response_model=MomentumOut)
async def momentum_route(
    date: str | None = Query(default=None, description="YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if date is not None:
        try:
            d = date_type.fromisoformat(date)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD.",
            ) from e
    else:
        d = await today(db, current_user.id)
    return await momentum(db, current_user.id, d)


async def _snooze_or_raise(db: AsyncSession, user_id: str, slot_id: str) -> SnoozeOut:
    block = await get_slot(db, user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        result = await snooze_slot(db, user_id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return SnoozeOut(
        slot=await _slot_out(db, user_id, result.block), recommend_replan=result.recommend_replan
    )


async def _cancel_or_raise(
    db: AsyncSession,
    user_id: str,
    slot_id: str,
    reason: str | None,
    scope: str | None = None,
) -> TimeBlockOut:
    """The cancel gesture: record the reason, and end the recurrence if asked.

    ``this`` cancels the one occurrence; ``following``/``all`` also end the
    series through ``end_series_from``, while the occurrence itself keeps the
    cancelled status and reason (the gesture writes the record).
    """
    block = await get_slot(db, user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if block.status != "planned":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot already changed")
    try:
        if scope in ("following", "all") and block.series_id is None:
            raise ValueError("This slot isn't part of a repeating series.")
        await cancel_slot(db, user_id, block, reason=reason)
        if scope in ("following", "all"):
            await end_series_from(db, user_id, block, scope=scope)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await record_focus_act(db, user_id, block, "cancelled")
    return await _slot_out(db, user_id, block)


@router.post("/slots/{slot_id}/snooze", response_model=SnoozeOut)
async def snooze_slot_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _snooze_or_raise(db, current_user.id, slot_id)


@router.post("/slots/{slot_id}/cancel", response_model=TimeBlockOut)
async def cancel_slot_action_route(
    slot_id: str,
    req: SlotCancelRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Cancel a planned block, optionally recording why and ending the series."""
    result = await _cancel_or_raise(db, current_user.id, slot_id, req.reason, req.scope)
    await db.commit()
    return result


async def _create_feedback_or_raise(
    db: AsyncSession, user_id: str, slot_id: str, req: SessionFeedbackCreate
) -> SessionFeedbackOut:
    """The one place a focus block's feedback is created (web and phone share it)."""
    block = await get_slot(db, user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if await get_session_feedback(db, user_id, slot_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feedback already exists")
    try:
        feedback = await create_session_feedback(
            db,
            user_id,
            block,
            focus_rating=req.focus_rating,
            work_rating=req.work_rating,
            note=req.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    if feedback.note:
        try:
            await save_feedback_lesson(db, user_id, block, feedback)
            await db.commit()
        except Exception:
            logger.exception("Feedback lesson extraction failed block=%s", block.id)
    return SessionFeedbackOut.model_validate(feedback)


@router.post("/slots/{slot_id}/feedback", response_model=SessionFeedbackOut)
async def create_feedback_route(
    slot_id: str,
    req: SessionFeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _create_feedback_or_raise(db, current_user.id, slot_id, req)


@router.get("/device/today", response_model=list[DeviceTodaySlotOut])
async def device_today_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    blocks = await list_slots_for_day(db, device.user_id, await today(db, device.user_id))
    return [DeviceTodaySlotOut.model_validate(block) for block in blocks]


@router.get("/device/tasks", response_model=DeviceTasksOut)
async def device_tasks_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """The Today tab's day read: tasks due + the period's quota cards.

    The envelope is additive (#279): the route used to return the bare task
    list, and old APKs already tolerate a `{"tasks": [...]}` wrapper, so they
    keep reading the same rows. Quotas are the tasks domain's derived cards and
    Today is actionable, so a met quota is absent here exactly as on the board
    (the week line still states it on the web).
    """
    day = await today(db, device.user_id)
    tasks = await list_due_tasks(db, device.user_id)
    statuses = await quota_statuses(db, device.user_id, day=day, include_met=False)
    return DeviceTasksOut(
        tasks=[DeviceTaskOut.model_validate(task) for task in tasks],
        quotas=[QuotaCard.from_status(status) for status in statuses],
    )


@router.get("/device/home-tasks", response_model=DeviceTasksOut)
async def device_home_tasks_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """The phone Home's task list: the board's TODAY zone, as the web Home reads it.

    One definition of "open" and of today (the tasks domain's whiteboard read):
    open tasks scheduled today or earlier, today's owner-skipped rows, and today's
    crossed-off rows merged back in place, so a row completed on the phone keeps
    its position and can be reopened. The backlog is not today's list.
    """
    day = await today(db, device.user_id)
    board = await read_whiteboard(db, device.user_id, day=day)
    cards = [*board.zones.today, *board.zones.crossed_off]
    cards.sort(key=lambda c: (c.board_rank is None, c.board_rank or 0, c.created_at, c.task_id))
    ids = [c.task_id for c in cards]
    rows = {
        t.id: t
        for t in (
            await db.execute(select(Task).where(Task.user_id == device.user_id, Task.id.in_(ids)))
        )
        .scalars()
        .all()
    }
    statuses = await quota_statuses(db, device.user_id, day=day, include_met=False)
    return DeviceTasksOut(
        tasks=[DeviceTaskOut.model_validate(rows[i]) for i in ids if i in rows],
        quotas=[QuotaCard.from_status(status) for status in statuses],
    )


@router.post("/device/quota/{series_id}/log", response_model=QuotaCard)
async def device_log_quota_route(
    series_id: str,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Log one quota completion for the device user's local today (#279).

    The card is recomputed and returned so the Today tab can reconcile without a
    second round trip. Like the other device writes this appends no Conversation
    message; a duplicate day is a 409, never a 500, and a date-set series is a
    400 (there is nothing to log off-plan).
    """
    try:
        series = await get_owned_series(db, device.user_id, series_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    day = await today(db, device.user_id)
    try:
        await log_quota_occurrence(db, device.user_id, series, day)
    except DuplicateQuotaLogError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    # include_met=True: the caller just logged the completion that may have met the
    # period, and needs the card's new state even though Today would hide it.
    statuses = await quota_statuses(
        db, device.user_id, day=day, series_ids=[series_id], include_met=True
    )
    if not statuses:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quota card not found")
    return QuotaCard.from_status(statuses[0])


@router.post("/device/tasks", response_model=DeviceTaskOut, status_code=status.HTTP_201_CREATED)
async def device_create_task_route(
    req: DeviceTaskCreateRequest,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Create a task from the Today tab's "+ Add task" (#141).

    Goes through the tasks creation service, so the Today tab asks the same
    ADR-0039 duplicate question as the JWT create route and the Assistant. An
    open match returns the same ``409 similar_tasks`` envelope; a match the user
    completed recently is additive context on the 201 (the task is created), so
    the shipped Android client needs no change.
    """
    data = req.model_dump()
    try:
        created = await creation.create_task_request(
            db,
            device.user_id,
            payload=data,
            source=creation.TaskCreationSource.user,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    if created.duplicates:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=creation.similar_tasks_conflict(created.duplicates),
        )
    task = await get_task(db, device.user_id, created.detail["task_id"])
    await db.commit()
    out = DeviceTaskOut.model_validate(task)
    out.completed_match = created.completed_match
    out.completed_match_note = created.completed_match_note
    return out


@router.post("/device/slots/{slot_id}/complete", response_model=CompletionOut)
async def device_complete_route(
    slot_id: str,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Mark a slot done without appending a Conversation message (#141).

    Mirrors the JWT ``/slots/{id}/complete`` lifecycle, but scoped to the
    device's user and returning the same completion summary.
    """
    block = await get_slot(db, device.user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        result = await complete_slot(db, device.user_id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return CompletionOut(
        slot=await _slot_out(db, device.user_id, result.slot),
        summary=result.summary,
        done_today=result.done_today,
        planned_today=result.planned_today,
        milestone=result.milestone,
    )


@router.post("/device/slots/{slot_id}/snooze", response_model=SnoozeOut)
async def device_snooze_route(
    slot_id: str,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    return await _snooze_or_raise(db, device.user_id, slot_id)


@router.post("/device/slots/{slot_id}/cancel", response_model=TimeBlockOut)
async def device_cancel_route(
    slot_id: str,
    req: SlotCancelRequest,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    result = await _cancel_or_raise(db, device.user_id, slot_id, req.reason, req.scope)
    await db.commit()
    return result


@router.post("/device/slots/{slot_id}/feedback", response_model=SessionFeedbackOut)
async def device_focus_feedback_route(
    slot_id: str,
    req: SessionFeedbackCreate,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    return await _create_feedback_or_raise(db, device.user_id, slot_id, req)


@router.patch("/slots/{block_id}/feedback", response_model=SessionFeedbackOut)
async def update_feedback_route(
    block_id: str,
    req: SessionFeedbackUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    note_changed = req.note is not None and req.note != feedback.note
    block = await get_slot(db, current_user.id, block_id)
    updated = await update_session_feedback(
        db,
        block,
        feedback,
        focus_rating=req.focus_rating,
        work_rating=req.work_rating,
        note=req.note,
    )
    await db.commit()
    if note_changed and block is not None:
        try:
            await save_feedback_lesson(db, current_user.id, block, updated)
            await db.commit()
        except Exception:
            logger.exception("Feedback lesson re-extraction failed block=%s", block_id)
    return SessionFeedbackOut.model_validate(updated)


@router.get("/slots/{block_id}/feedback", response_model=SessionFeedbackOut)
async def get_feedback_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    return SessionFeedbackOut.model_validate(feedback)


@router.delete("/slots/{block_id}/feedback")
async def delete_feedback_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    await delete_session_feedback(db, feedback)
    await db.commit()
    return {"ok": True}
