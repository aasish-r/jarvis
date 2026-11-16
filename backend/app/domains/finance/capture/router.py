"""HTTP surface for capture: the review queue.

The review decisions are JWT/owner-scoped like the rest of finance. Evidence
arrives from a server-side source (email, spec #350), never from a client
upload route.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.finance.capture import service
from app.domains.finance.capture.schemas import (
    AcceptCandidateRequest,
    AcceptCandidateResponse,
    ReviewCandidateResponse,
)

router = APIRouter(prefix="/api/finance", tags=["finance"])


def _candidate_error(exc: ValueError) -> HTTPException:
    """A missing/foreign candidate is a 404; everything else (Head, state) is 400."""
    message = str(exc).lower()
    not_found = ("candidate not found" in message) or ("evidence is missing" in message)
    code = status.HTTP_404_NOT_FOUND if not_found else status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=str(exc))


@router.get("/review", response_model=list[ReviewCandidateResponse])
async def review_list_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_review(db, current_user.id)


@router.post(
    "/review/{candidate_id}/accept",
    response_model=AcceptCandidateResponse,
)
async def review_accept_route(
    candidate_id: str,
    payload: AcceptCandidateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await service.accept_review(
            db,
            current_user.id,
            candidate_id,
            head_id=payload.head_id if payload is not None else None,
            head_name=payload.head if payload is not None else None,
            direction=payload.direction if payload is not None else None,
        )
    except ValueError as exc:
        raise _candidate_error(exc) from exc
    await db.commit()
    return result


@router.post(
    "/review/{candidate_id}/ignore",
    response_model=ReviewCandidateResponse,
)
async def review_ignore_route(
    candidate_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await service.ignore_review(db, current_user.id, candidate_id)
    except ValueError as exc:
        raise _candidate_error(exc) from exc
    await db.commit()
    return result
