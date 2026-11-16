import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.first_run import ensure_first_observation
from app.domains.suggestions.schemas import (
    BulkActionRequest,
    PlanningSuggestionEdit,
    SuggestionEdit,
    SuggestionFieldsEdit,
    SuggestionResponse,
)
from app.domains.suggestions.service import (
    approve_suggestion,
    bulk_action,
    count_pending,
    dismiss_suggestion,
    get_suggestion,
    list_pending,
    list_pending_planning,
    reparse_suggestion,
    update_suggestion,
    update_task_suggestion_fields,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])


@router.get("", response_model=list[SuggestionResponse])
async def list_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if await ensure_first_observation(db, current_user.id) is not None:
        await db.commit()
    suggestions = await list_pending(db, current_user.id)
    return [SuggestionResponse.model_validate(s) for s in suggestions]


@router.get("/count")
async def count_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if await ensure_first_observation(db, current_user.id) is not None:
        await db.commit()
    count = await count_pending(db, current_user.id)
    return {"count": count}


@router.get("/planning", response_model=list[SuggestionResponse])
async def list_planning_suggestions_route(
    journal_date: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestions = await list_pending_planning(db, current_user.id, journal_date)
    return [SuggestionResponse.model_validate(s) for s in suggestions]


@router.patch("/{suggestion_id}/planning", response_model=SuggestionResponse)
async def update_planning_suggestion_route(
    suggestion_id: str,
    req: PlanningSuggestionEdit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion or suggestion.type not in {"task_update", "tomorrow_candidate"}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    parsed = {**(suggestion.parsed_data or {}), **req.model_dump(exclude_unset=True)}
    if suggestion.type == "task_update" and not parsed.get("target_task_id"):
        raise HTTPException(status_code=422, detail="Task update requires a target task")
    if parsed.get("target_task_id"):
        from app.domains.tasks.service import get_task

        if not await get_task(db, current_user.id, parsed["target_task_id"]):
            raise HTTPException(status_code=422, detail="Task update target not found")
    if suggestion.type == "tomorrow_candidate" and parsed.get("prefer_tomorrow") is not True:
        raise HTTPException(status_code=422, detail="Tomorrow candidate must prefer tomorrow")
    updated = await update_suggestion(db, suggestion, {"parsed_data": parsed})
    await db.commit()
    return SuggestionResponse.model_validate(updated)


@router.patch("/{suggestion_id}/fields", response_model=SuggestionResponse)
async def update_suggestion_fields_route(
    suggestion_id: str,
    req: SuggestionFieldsEdit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The review Pane's direct edit of a pending task suggestion.

    The same write seam the Assistant's ``suggestions.update`` Capability uses, so
    the right-hand form and a chat edit cannot diverge. Task-type only: every other
    suggestion type has its own editor or the LLM reparse route.
    """
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    if suggestion.type != "task":
        raise HTTPException(
            status_code=422,
            detail={
                "error": "not_editable",
                "message": "Only task suggestions can be edited field by field.",
            },
        )
    if suggestion.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "already_resolved",
                "message": f"Suggestion is already {suggestion.status}.",
            },
        )
    try:
        updated = await update_task_suggestion_fields(
            db, current_user.id, suggestion_id, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid_fields", "message": str(exc)},
        ) from exc
    await db.commit()
    return SuggestionResponse.model_validate(updated)


@router.patch("/{suggestion_id}", response_model=SuggestionResponse)
async def update_suggestion_route(
    suggestion_id: str,
    req: SuggestionEdit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        logger.info("Suggestion not found id=%s user=%s", suggestion_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    try:
        updated = await reparse_suggestion(db, suggestion, req.body_text)
    except Exception as exc:
        logger.warning("Suggestion reparse failed id=%s user=%s", suggestion_id, current_user.id)
        raise HTTPException(status_code=422, detail="Couldn't parse — try rephrasing") from exc
    await db.commit()
    return SuggestionResponse.model_validate(updated)


@router.post("/{suggestion_id}/dismiss")
async def dismiss_suggestion_route(
    suggestion_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        logger.info("Suggestion not found id=%s user=%s", suggestion_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    await dismiss_suggestion(db, suggestion)
    await db.commit()
    return {"dismissed": True}


@router.post("/{suggestion_id}/approve")
async def approve_suggestion_route(
    suggestion_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        logger.info("Suggestion not found id=%s user=%s", suggestion_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    if suggestion.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "already_resolved",
                "message": f"Suggestion is already {suggestion.status}",
            },
        )
    if coaching_suggestions.is_opened_not_approved(suggestion.type):
        # Opening a check-back or a Money question seeds the conversation; it is
        # never approved. The Android bell's generic Approve affordance is
        # replaced in #190.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "opened_not_approved",
                "message": "Open it to answer it; it is not approved.",
            },
        )
    try:
        created = await approve_suggestion(db, suggestion)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": "integrity", "message": str(exc)},
        ) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid suggestion data") from exc
    await db.commit()
    return {"approved": True, "created_record": created}


@router.post("/bulk")
async def bulk_action_route(
    req: BulkActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    actions_dicts = [a.model_dump() for a in req.actions]
    processed = await bulk_action(db, current_user.id, actions_dicts)
    await db.commit()
    return {"processed": processed}
