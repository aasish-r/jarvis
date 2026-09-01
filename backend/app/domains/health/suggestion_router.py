from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.journal import confirm_health_suggestion
from app.domains.health.occurrence_router import occurrence_response
from app.domains.health.schemas import HealthSuggestionConfirmRequest

router = APIRouter(prefix="/api/health/suggestions", tags=["health"])


@router.post("/{suggestion_id}/confirm")
async def confirm_health_suggestion_route(
    suggestion_id: str,
    payload: HealthSuggestionConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    if profile_user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Health profile not found"
        )
    try:
        occurrence = await confirm_health_suggestion(db, current_user.id, suggestion_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return {"occurrence": await occurrence_response(db, occurrence)}
