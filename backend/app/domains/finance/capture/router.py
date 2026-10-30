"""HTTP surface for Gmail capture: the separate grant, review queue and callback.

The connection routes live under ``/api/finance/mail`` and are JWT/owner-scoped
like the rest of finance. The OAuth callback is mounted without the ``/api``
prefix because that is the URI registered with Google, and it redirects to the
Money workspace with a quiet status marker — never to an attacker-supplied
``next`` (open-redirect defense, the same rule as the Calendar callback).
"""

from __future__ import annotations

import logging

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
    MailConnectionStatus,
    MailConnectResponse,
    ReviewCandidateResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/finance", tags=["finance"])
oauth_callback_router = APIRouter(tags=["finance"])


def _redirect(path: str) -> RedirectResponse:
    base = settings.frontend_origin.rstrip("/")
    return RedirectResponse(url=f"{base}{path}", status_code=302)


def _bad_request(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _candidate_error(exc: ValueError) -> HTTPException:
    """A missing/foreign candidate is a 404; a wrong-state one is a 400."""
    code = (
        status.HTTP_404_NOT_FOUND
        if "not found" in str(exc).lower()
        else status.HTTP_400_BAD_REQUEST
    )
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
