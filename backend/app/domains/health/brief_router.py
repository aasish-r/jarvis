from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.access import resolve_health_profile
from app.domains.health.briefs import (
    assemble_content,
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


def _shared_payload(payload: VisitBriefCreate | VisitBriefUpdate):
    return payload.model_copy(
        update={
            "include_period_overlap": False,
            "include_excerpts": False,
            "excerpt_occurrence_ids": [],
            "image_attachment_ids": [],
        }
    )


async def _shared_response(db: AsyncSession, owner_id: str, brief) -> VisitBriefResponse:
    response = VisitBriefResponse.model_validate(brief)
    return response.model_copy(
        update={
            "include_period_overlap": False,
            "include_excerpts": False,
            "excerpt_occurrence_ids": [],
            "image_attachment_ids": [],
            "content_text": await assemble_content(db, owner_id, brief, include_excluded=False),
        }
    )


@router.post("", response_model=VisitBriefResponse, status_code=status.HTTP_201_CREATED)
async def create_brief_route(
    payload: VisitBriefCreate,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        brief = await create_brief(
            db, owner.id, _shared_payload(payload) if owner.id != current_user.id else payload
        )
        return await _shared_response(db, owner.id, brief) if owner.id != current_user.id else brief
    except (LookupError, ValueError) as exc:
        raise _error(exc) from exc


@router.get("", response_model=list[VisitBriefResponse])
async def list_briefs_route(
    domain: str = Query(),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if domain not in BRIEF_SCOPES:
        raise HTTPException(status_code=422, detail="Invalid health domain")
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
    except LookupError as exc:
        raise _error(exc) from exc
    briefs = await list_briefs(db, owner.id, domain)
    if owner.id == current_user.id:
        return briefs
    return [await _shared_response(db, owner.id, brief) for brief in briefs]


@router.get("/{brief_id}", response_model=VisitBriefResponse)
async def get_brief_route(
    brief_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        brief = await get_brief(db, owner.id, brief_id)
        return await _shared_response(db, owner.id, brief) if owner.id != current_user.id else brief
    except LookupError as exc:
        raise _error(exc) from exc


@router.patch("/{brief_id}", response_model=VisitBriefResponse)
async def update_brief_route(
    brief_id: str,
    payload: VisitBriefUpdate,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        brief = await update_brief(
            db,
            owner.id,
            brief_id,
            _shared_payload(payload) if owner.id != current_user.id else payload,
        )
        return await _shared_response(db, owner.id, brief) if owner.id != current_user.id else brief
    except (LookupError, ValueError) as exc:
        raise _error(exc) from exc


@router.post("/{brief_id}/regenerate", response_model=VisitBriefResponse)
async def regenerate_brief_route(
    brief_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        brief = await get_brief(db, owner.id, brief_id)
        if owner.id != current_user.id:
            return await _shared_response(db, owner.id, brief)
        return await regenerate_brief(db, owner.id, brief_id)
    except LookupError as exc:
        raise _error(exc) from exc
