from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.access import resolve_health_profile, resolve_period_profile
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


def _shared_payload(payload: VisitBriefCreate | VisitBriefUpdate, *, include_period_data: bool):
    include_period_overlap = payload.include_period_overlap
    updates = {
        "include_excerpts": False,
        "excerpt_occurrence_ids": [],
        "image_attachment_ids": [],
    }
    if isinstance(payload, VisitBriefCreate) or (
        "include_period_overlap" in payload.model_fields_set
    ):
        updates["include_period_overlap"] = include_period_overlap and include_period_data
    return payload.model_copy(update=updates)


async def _shared_response(
    db: AsyncSession, owner_id: str, brief, *, include_period_data: bool
) -> VisitBriefResponse:
    response = VisitBriefResponse.model_validate(brief)
    return response.model_copy(
        update={
            "include_period_overlap": brief.include_period_overlap and include_period_data,
            "include_excerpts": False,
            "excerpt_occurrence_ids": [],
            "image_attachment_ids": [],
            "content_text": await assemble_content(
                db,
                owner_id,
                brief,
                include_period_data=include_period_data,
                include_excluded=False,
            ),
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
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_data = False
        else:
            include_period_data = True
        brief = await create_brief(
            db,
            owner.id,
            _shared_payload(payload, include_period_data=include_period_data)
            if owner.id != current_user.id
            else payload,
        )
        await db.commit()
        return (
            await _shared_response(db, owner.id, brief, include_period_data=include_period_data)
            if owner.id != current_user.id
            else brief
        )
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
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_data = False
        else:
            include_period_data = True
    except LookupError as exc:
        raise _error(exc) from exc
    briefs = await list_briefs(db, owner.id, domain)
    if owner.id == current_user.id:
        return briefs
    return [
        await _shared_response(db, owner.id, brief, include_period_data=include_period_data)
        for brief in briefs
    ]


@router.get("/{brief_id}", response_model=VisitBriefResponse)
async def get_brief_route(
    brief_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_briefs")
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_data = False
        else:
            include_period_data = True
        brief = await get_brief(db, owner.id, brief_id)
        return (
            await _shared_response(db, owner.id, brief, include_period_data=include_period_data)
            if owner.id != current_user.id
            else brief
        )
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
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_data = False
        else:
            include_period_data = True
        brief = await update_brief(
            db,
            owner.id,
            brief_id,
            _shared_payload(payload, include_period_data=include_period_data)
            if owner.id != current_user.id
            else payload,
        )
        await db.commit()
        return (
            await _shared_response(db, owner.id, brief, include_period_data=include_period_data)
            if owner.id != current_user.id
            else brief
        )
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
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_data = False
        else:
            include_period_data = True
        brief = await get_brief(db, owner.id, brief_id)
        if owner.id != current_user.id:
            return await _shared_response(
                db, owner.id, brief, include_period_data=include_period_data
            )
        regenerated = await regenerate_brief(db, owner.id, brief_id)
        await db.commit()
        return regenerated
    except LookupError as exc:
        raise _error(exc) from exc
