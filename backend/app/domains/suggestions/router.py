import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.suggestions.schemas import (
    BulkActionRequest,
    SuggestionEdit,
    SuggestionResponse,
)
from app.domains.suggestions.service import (
    approve_suggestion,
    bulk_action,
    count_pending,
    dismiss_suggestion,
    get_suggestion,
    list_pending,
    reparse_suggestion,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])


@router.get("", response_model=list[SuggestionResponse])
async def list_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestions = await list_pending(db, current_user.id)
    return [SuggestionResponse.model_validate(s) for s in suggestions]


@router.get("/count")
async def count_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    count = await count_pending(db, current_user.id)
    return {"count": count}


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
    try:
        created = await approve_suggestion(db, suggestion)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": "integrity", "message": str(exc)},
        ) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid suggestion data") from exc
    return {"approved": True, "created_record": created}


@router.post("/bulk")
async def bulk_action_route(
    req: BulkActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    actions_dicts = [a.model_dump() for a in req.actions]
    processed = await bulk_action(db, current_user.id, actions_dicts)
    return {"processed": processed}
