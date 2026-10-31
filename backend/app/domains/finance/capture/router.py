"""HTTP surface for capture: the review queue and Android device ingest.

The review decisions are JWT/owner-scoped like the rest of finance. Android
capture uses the same device-token auth as every other paired-device surface
(``get_device_from_token``): the token's device row supplies the owner, so a
phone can upload only its owner's evidence and never chooses a user id.

v1 capture is phone-only; there is no email/Gmail route here.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.finance.capture import service
from app.domains.finance.capture.schemas import (
    AcceptCandidateRequest,
    AcceptCandidateResponse,
    DeviceCaptureBatch,
    DeviceIngestReport,
    ReviewCandidateResponse,
)
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

router = APIRouter(prefix="/api/finance", tags=["finance"])


def _bad_request(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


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


@router.post(
    "/device/ingest",
    response_model=DeviceIngestReport,
    status_code=status.HTTP_202_ACCEPTED,
)
async def device_ingest_route(
    payload: DeviceCaptureBatch,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    """Accept a filtered batch from a paired Android device.

    The device token resolves the owner (a phone cannot name a user); the batch
    is capped and idempotent per item, and every accepted item becomes immutable
    evidence that runs through the same parser/matcher for every phone capture. Ambiguous items
    are staged for the Money review strip rather than booked.
    """
    try:
        report = await service.ingest_device_batch(db, device.user_id, payload)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    device.last_seen_at = datetime.now(UTC).replace(tzinfo=None)
    await db.commit()
    return report
