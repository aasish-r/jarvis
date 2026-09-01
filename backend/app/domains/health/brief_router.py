from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.access import resolve_health_profile
from app.domains.health.briefs import (
    create_brief,
    get_brief,
    list_briefs,
    regenerate_brief,
    update_brief,
)
from app.domains.health.constants import BRIEF_SCOPES
from app.domains.health.schemas import VisitBriefCreate, VisitBriefResponse, VisitBriefUpdate

router = APIRouter(prefix="/api/health/briefs", tags=["health"])


def _error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND if isinstance(exc, LookupError) else 422,
        detail=str(exc),
    )


@router.post("", response_model=VisitBriefResponse, status_code=status.HTTP_201_CREATED)
async def create_brief_route(
    payload: VisitBriefCreate,
    profile_user_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        return await create_brief(db, owner.id, payload)
    except (LookupError, ValueError) as exc:
        raise _error(exc) from exc


@router.get("", response_model=list[VisitBriefResponse])
async def list_briefs_route(
    domain: str = Query(),
    profile_user_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if domain not in BRIEF_SCOPES:
        raise HTTPException(status_code=422, detail="Invalid health domain")
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
    except LookupError as exc:
        raise _error(exc) from exc
    return await list_briefs(db, owner.id, domain)


@router.get("/{brief_id}", response_model=VisitBriefResponse)
async def get_brief_route(
    brief_id: str,
    profile_user_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        return await get_brief(db, owner.id, brief_id)
    except LookupError as exc:
        raise _error(exc) from exc


@router.patch("/{brief_id}", response_model=VisitBriefResponse)
async def update_brief_route(
    brief_id: str,
    payload: VisitBriefUpdate,
    profile_user_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        return await update_brief(db, owner.id, brief_id, payload)
    except (LookupError, ValueError) as exc:
        raise _error(exc) from exc


@router.post("/{brief_id}/regenerate", response_model=VisitBriefResponse)
async def regenerate_brief_route(
    brief_id: str,
    profile_user_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        return await regenerate_brief(db, owner.id, brief_id)
    except LookupError as exc:
        raise _error(exc) from exc
