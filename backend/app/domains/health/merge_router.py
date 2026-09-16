from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.access import resolve_health_profile, resolve_period_profile
from app.domains.health.merges import list_merge_candidates, merge_issues, reverse_merge
from app.domains.health.schemas import HealthMergeCandidate, HealthMergeRequest, HealthMergeResponse

router = APIRouter(prefix="/api/health", tags=["health"])


def _error(exc: LookupError | ValueError):
    code = status.HTTP_404_NOT_FOUND if isinstance(exc, LookupError) else status.HTTP_409_CONFLICT
    raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.get("/issues/{issue_id}/merge-candidates", response_model=list[HealthMergeCandidate])
async def merge_candidates_route(
    issue_id: str,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if date_from and date_to and date_to < date_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        try:
            await resolve_period_profile(db, current_user.id, owner.id, "view")
        except LookupError:
            include_period_overlap = False
        else:
            include_period_overlap = True
        return await list_merge_candidates(
            db,
            owner.id,
            issue_id,
            date_from,
            date_to,
            include_period_overlap=include_period_overlap,
            include_excerpts=owner.id == current_user.id,
        )
    except (LookupError, ValueError) as exc:
        _error(exc)


@router.post("/issues/{issue_id}/merge", response_model=HealthMergeResponse)
async def merge_issues_route(
    issue_id: str,
    payload: HealthMergeRequest,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        merge = await merge_issues(
            db,
            owner.id,
            issue_id,
            payload.destination_issue_id,
            payload.canonical_name,
            payload.primary_category,
        )
        await db.commit()
        return merge
    except (LookupError, ValueError) as exc:
        _error(exc)


@router.post("/merges/{merge_id}/reverse", response_model=HealthMergeResponse)
async def reverse_merge_route(
    merge_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        merge = await reverse_merge(db, owner.id, merge_id)
        await db.commit()
        return merge
    except (LookupError, ValueError) as exc:
        _error(exc)
