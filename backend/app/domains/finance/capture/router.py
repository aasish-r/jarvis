"""HTTP surface for capture: the Gmail connection, its callback and the review queue.

The connection and review routes are JWT/owner-scoped like the rest of finance.
The OAuth callback is mounted without the ``/api`` prefix because that is the URI
registered with Google; it redirects to the Money workspace with a quiet status
marker and never honours a ``next`` parameter (open-redirect defense, the same
rule as the Calendar callback). Evidence arrives from the server-side Gmail
sync, never from a client upload route.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.finance.capture import gmail_client, gmail_service, service
from app.domains.finance.capture.schemas import (
    AcceptCandidateRequest,
    AcceptCandidateResponse,
    GmailConnectionStatus,
    GmailConnectResponse,
    GmailSyncStarted,
    ReviewCandidateResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/finance", tags=["finance"])
oauth_callback_router = APIRouter(tags=["finance"])


def _redirect(path: str) -> RedirectResponse:
    base = settings.frontend_origin.rstrip("/")
    return RedirectResponse(url=f"{base}{path}", status_code=302)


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


# --- Gmail connection ---------------------------------------------------------


@router.get("/gmail/connection", response_model=GmailConnectionStatus)
async def gmail_connection_status_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await gmail_service.get_status(db, current_user.id)


@router.get("/gmail/connect", response_model=GmailConnectResponse)
async def gmail_connect_route(current_user: User = Depends(get_current_user)):
    """Return the consent URL; the SPA navigates to it full-page."""
    state = gmail_service.make_oauth_state(current_user.id)
    try:
        auth_url = gmail_client.build_authorization_url(state)
    except ValueError as exc:  # redirect URI not configured
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return GmailConnectResponse(auth_url=auth_url)


@router.delete("/gmail/connection", status_code=status.HTTP_204_NO_CONTENT)
async def gmail_disconnect_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await gmail_service.disconnect(db, current_user.id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/gmail/sync",
    response_model=GmailSyncStarted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def gmail_sync_now_route(
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Owner-triggered "sync now": one bounded pass, run after the response."""
    connection = await gmail_service.get_connection(db, current_user.id)
    if connection is None or connection.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Gmail is not connected.")
    background.add_task(gmail_service.run_user_sync, current_user.id)
    return GmailSyncStarted()


@oauth_callback_router.get("/auth/google/finance/callback")
async def finance_gmail_oauth_callback_route(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Google's redirect for the finance connection, back to the Money page."""
    if error or not code or not state:
        return _redirect("/money?gmail=error")
    try:
        user_id = gmail_service.verify_oauth_state(state)
    except ValueError:
        return _redirect("/money?gmail=error")
    try:
        await gmail_service.connect(db, user_id, code)
        await db.commit()
    except Exception:  # noqa: BLE001 - a quiet redirect, never leak the cause
        logger.exception("finance gmail connect failed user=%s", user_id)
        return _redirect("/money?gmail=error")
    return _redirect("/money?gmail=connected")
