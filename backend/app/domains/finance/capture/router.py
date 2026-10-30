"""HTTP surface for capture: the Gmail grant, review queue, callback and device ingest.

The connection routes live under ``/api/finance/mail`` and are JWT/owner-scoped
like the rest of finance. The OAuth callback is mounted without the ``/api``
prefix because that is the URI registered with Google, and it redirects to the
Money workspace with a quiet status marker — never to an attacker-supplied
``next`` (open-redirect defense, the same rule as the Calendar callback).

Android capture uses the same device-token auth as every other paired-device
surface (``get_device_from_token``): the token's device row supplies the owner,
so a phone can upload only its owner's evidence and never chooses a user id.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.finance.capture import mail_client, service
from app.domains.finance.capture.schemas import (
    AcceptCandidateRequest,
    AcceptCandidateResponse,
    DeviceCaptureBatch,
    DeviceIngestReport,
    MailConnectionStatus,
    MailConnectResponse,
    ReviewCandidateResponse,
)
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/finance", tags=["finance"])
oauth_callback_router = APIRouter(tags=["finance"])


def _redirect(path: str) -> RedirectResponse:
    base = settings.frontend_origin.rstrip("/")
    return RedirectResponse(url=f"{base}{path}", status_code=302)


def _bad_request(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _candidate_error(exc: ValueError) -> HTTPException:
    """A missing/foreign candidate is a 404; everything else (Head, state) is 400."""
    message = str(exc).lower()
    not_found = ("candidate not found" in message) or ("evidence is missing" in message)
    code = status.HTTP_404_NOT_FOUND if not_found else status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=str(exc))


@router.get("/mail/connection", response_model=MailConnectionStatus)
async def mail_connection_status_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_status(db, current_user.id)


@router.get("/mail/connect", response_model=MailConnectResponse)
async def mail_connect_route(
    current_user: User = Depends(get_current_user),
):
    """Return the consent URL; the SPA navigates to it full-page."""
    state = service.make_oauth_state(current_user.id)
    return MailConnectResponse(auth_url=mail_client.build_authorization_url(state))


@router.delete("/mail/connection", status_code=status.HTTP_204_NO_CONTENT)
async def mail_disconnect_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.disconnect(db, current_user.id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    evidence that runs through the same parser/matcher as Gmail. Ambiguous items
    are staged for the Money review strip rather than booked.
    """
    try:
        report = await service.ingest_device_batch(db, device.user_id, payload)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    device.last_seen_at = datetime.now(UTC).replace(tzinfo=None)
    await db.commit()
    return report


@oauth_callback_router.get("/auth/google/finance/callback")
async def finance_gmail_oauth_callback_route(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Google's redirect for the finance connection → back to the Money page."""
    if error:
        return _redirect("/money?gmail=error&reason=user_cancelled")
    if not code or not state:
        return _redirect("/money?gmail=error&reason=missing")
    try:
        user_id = service.verify_oauth_state(state)
    except ValueError:
        return _redirect("/money?gmail=error&reason=invalid_state")
    try:
        await service.connect(db, user_id, code)
        await db.commit()
    except Exception:  # noqa: BLE001 — translate to a quiet redirect, never leak
        logger.exception("finance gmail connect failed user=%s", user_id)
        return _redirect("/money?gmail=error&reason=exchange_failed")
    return _redirect("/money?gmail=connected")
