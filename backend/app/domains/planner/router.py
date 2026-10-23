"""Planner domain router — slot CRUD + compute_day endpoint (D-28).

Mounts at /api/planner. All endpoints require JWT auth.
"""

import logging
from datetime import date as date_type
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today, user_tz
from app.domains.planner.compute_day import compute_day
from app.domains.planner.handoff import select_tasks_in_order
from app.domains.planner.schemas import (
    CompletionOut,
    DayPlan,
    DeviceTaskCreateRequest,
    DeviceTaskOut,
    DeviceTodaySlotOut,
    MomentumOut,
    SessionFeedbackCreate,
    SessionFeedbackOut,
    SessionFeedbackUpdate,
    SlotCancelRequest,
    SlotCreateRequest,
    SlotUpdateRequest,
    SnoozeOut,
    TimeBlockOut,
)
from app.domains.planner.service import (
    assert_block_accepts_feedback,
    cancel_slot,
    complete_slot,
    create_focus_checkin_feedback,
    create_session_feedback,
    create_slot,
    delete_session_feedback,
    delete_slot,
    extract_and_attach_learning,
    finish_focus_session,
    get_session_feedback,
    get_slot,
    list_due_tasks,
    list_slots_for_day,
    mark_session_done,
    mark_session_missed,
    momentum,
    snooze_slot,
    start_focus_session,
    uncomplete_slot,
    update_session_feedback,
    update_slot,
)
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.service import get_task
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

logger = logging.getLogger(__name__)


# ---- Request models for AI plan endpoints ----


class AiPlanRequest(BaseModel):
    date: str | None = None  # YYYY-MM-DD, defaults to user's today
    planning_answer: str | None = None
    #: Ordered task ids from the board handoff. When set, the day's candidates
    #: narrow to these tasks and the order becomes the suggested sequence;
    #: absent means the planner chooses as before.
    task_ids: list[str] | None = None


class AiPlanFeedbackRequest(BaseModel):
    action: Literal["accept", "reject", "modify"]
    block_index: int
    reason: str | None = None
    date: str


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


@router.post("/focus-sessions/start", response_model=TimeBlockOut)
async def start_focus_session_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block, created = await start_focus_session(db, current_user.id)
    await db.commit()
    payload = (await _slot_out(db, current_user.id, block)).model_dump(mode="json")
    if not created:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=payload)
    return payload


@router.post("/focus-sessions/{slot_id}/finish", response_model=TimeBlockOut)
async def finish_focus_session_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await finish_focus_session(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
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
async def cancel_slot_route(
    slot_id: str,
    scope: Literal["this", "following", "all"] = Query(default="this"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        await delete_slot(db, current_user.id, block, scope=scope)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return {"ok": True}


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
    db: AsyncSession, user_id: str, slot_id: str, reason: str | None
) -> TimeBlockOut:
    block = await get_slot(db, user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if block.status != "planned":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot already changed")
    return await _slot_out(db, user_id, await cancel_slot(db, user_id, block, reason=reason))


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
    result = await _cancel_or_raise(db, current_user.id, slot_id, req.reason)
    await db.commit()
    return result


@router.post("/slots/{slot_id}/feedback", response_model=SessionFeedbackOut)
async def focus_checkin_feedback_route(
    slot_id: str,
    req: SessionFeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if await get_session_feedback(db, current_user.id, slot_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feedback already exists")
    try:
        feedback = await create_focus_checkin_feedback(
            db,
            current_user.id,
            block,
            focus_rating=req.focus_rating,
            work_rating=req.work_rating,
            note=req.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return SessionFeedbackOut.model_validate(feedback)


@router.get("/device/today", response_model=list[DeviceTodaySlotOut])
async def device_today_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    blocks = await list_slots_for_day(db, device.user_id, await today(db, device.user_id))
    return [DeviceTodaySlotOut.model_validate(block) for block in blocks]


@router.get("/device/tasks", response_model=list[DeviceTaskOut])
async def device_tasks_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Tasks due for the Today tab, each carrying its life area (#141)."""
    tasks = await list_due_tasks(db, device.user_id)
    return [DeviceTaskOut.model_validate(task) for task in tasks]


@router.post("/device/tasks", response_model=DeviceTaskOut, status_code=status.HTTP_201_CREATED)
async def device_create_task_route(
    req: DeviceTaskCreateRequest,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Create a task from the Today tab's "+ Add task" (#141).

    Mirrors the JWT create route: the tasks dispatcher owns the status default,
    so this route only scopes the write to the device's user.
    """
    data = req.model_dump()
    try:
        detail = await apply_task_action(
            db, device.user_id, action="create", payload=data, record_audit=False
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    task = await get_task(db, device.user_id, detail["task_id"])
    await db.commit()
    return DeviceTaskOut.model_validate(task)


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
    result = await _cancel_or_raise(db, device.user_id, slot_id, req.reason)
    await db.commit()
    return result


@router.post("/device/slots/{slot_id}/feedback", response_model=SessionFeedbackOut)
async def device_focus_feedback_route(
    slot_id: str,
    req: SessionFeedbackCreate,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, device.user_id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if await get_session_feedback(db, device.user_id, slot_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feedback already exists")
    try:
        feedback = await create_focus_checkin_feedback(
            db,
            device.user_id,
            block,
            focus_rating=req.focus_rating,
            work_rating=req.work_rating,
            note=req.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    await db.commit()
    return SessionFeedbackOut.model_validate(feedback)


def _resolve_feedback_block_or_raise(block) -> None:
    try:
        assert_block_accepts_feedback(block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e


@router.post("/sessions/{block_id}/done", response_model=TimeBlockOut)
async def mark_done_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await mark_session_done(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _slot_out(db, current_user.id, updated)


@router.post("/sessions/{block_id}/missed", response_model=TimeBlockOut)
async def mark_missed_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await mark_session_missed(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _slot_out(db, current_user.id, updated)


@router.post("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
async def create_feedback_route(
    block_id: str,
    req: SessionFeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    existing = await get_session_feedback(db, current_user.id, block.id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already exists for this session. Use PATCH to edit.",
        )
    _resolve_feedback_block_or_raise(block)
    try:
        feedback = await create_session_feedback(
            db,
            current_user.id,
            block,
            focus_rating=req.focus_rating,
            work_rating=req.work_rating,
            missed_reason=req.missed_reason,
            note=req.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    try:
        await extract_and_attach_learning(db, current_user.id, block, feedback)
        await db.commit()
    except Exception:
        logger.exception("Feedback to learning extraction failed block=%s", block.id)
    return SessionFeedbackOut.model_validate(feedback)


@router.patch("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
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
        missed_reason=req.missed_reason,
        note=req.note,
    )
    await db.commit()
    if note_changed and block is not None:
        try:
            await extract_and_attach_learning(db, current_user.id, block, updated)
            await db.commit()
        except Exception:
            logger.exception("Feedback to learning re-extraction failed block=%s", block_id)
    return SessionFeedbackOut.model_validate(updated)


@router.get("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
async def get_feedback_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    return SessionFeedbackOut.model_validate(feedback)


@router.delete("/sessions/{block_id}/feedback")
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


# ---- AI Plan endpoints (Phase 11) ----


@router.post("/ai-plan")
async def generate_ai_plan(
    req: AiPlanRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Trigger AI day plan generation with validation retry (D-07, D-08).

    Returns 200 for both success and generation failure — failure is a valid
    domain outcome (the request was valid, generation just couldn't produce
    a valid plan).
    """
    from app.ai.day_planner import DayPlanner
    from app.ai.llm import get_llm_client
    from app.config import settings

    # Parse date (default to user's today)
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

    # Get current day plan as context
    day_plan = await compute_day(db, current_user.id, d)
    if req.task_ids:
        try:
            day_plan = await select_tasks_in_order(db, current_user.id, day_plan, req.task_ids)
        except LookupError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Instantiate planner and generate
    llm = get_llm_client(model=settings.planning_model)
    day_planner = DayPlanner(llm)

    try:
        result = await day_planner.generate_from_db(
            db, current_user.id, day_plan, planning_answer=req.planning_answer
        )
    except Exception:
        logger.exception("AI plan generation unexpected error user=%s", current_user.id)
        return {
            "error": True,
            "message": "Plan generation failed",
            "violations": [],
            "attempts": 0,
        }

    # Return result as-is (both success and validation-failure are 200)
    return result


@router.post("/ai-plan/feedback")
async def submit_ai_plan_feedback(
    req: AiPlanFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Log user's accept/reject/modify feedback for a proposed block (D-05).

    Stores in ai_audit_logs for future prompt improvement.
    """
    from app.ai.audit import log_llm_call

    await log_llm_call(
        db=db,
        user_id=current_user.id,
        action_type="day_plan_feedback",
        input_summary=f"block {req.block_index} {req.action}",
        output_data={
            "action": req.action,
            "block_index": req.block_index,
            "reason": req.reason,
            "date": req.date,
        },
        model_used="user_action",
    )

    return {"ok": True}
