"""HTTP routes for the GCal domain (Phase 8).

Two routers are exported:

  - ``router``                 prefix=/api/gcal — all auth-required endpoints
  - ``oauth_callback_router``  no prefix — hosts /auth/google/callback because
                               the redirect URI registered in GCP Cloud Console
                               does NOT include /api/

Open-redirect defense (Pitfall 7): ``/auth/google/callback`` NEVER reads or
honors a ``next`` query parameter. Post-callback target is hard-coded to
``/settings?gcal=...``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.gcal import client as gcal_client
from app.domains.gcal import service as gcal_service
from app.domains.gcal.schemas import (
    GCalCalendarResponse,
    GCalCalendarSelection,
    GCalConnectionStatus,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/gcal", tags=["gcal"])
oauth_callback_router = APIRouter(tags=["gcal"])


class GCalConnectAuthUrl(BaseModel):
    auth_url: str


@router.get("/connect", response_model=GCalConnectAuthUrl)
async def gcal_connect_route(
    current_user: User = Depends(get_current_user),
):
    """Return the Google OAuth authorization URL as JSON.

    The frontend calls this with its bearer token (Authorization header), then
    issues a full-page navigation to ``auth_url``. We cannot RedirectResponse
    directly because ``window.location.href`` does not carry the JWT bearer
    header — the browser navigation would land on this route unauthenticated.
    """
    state = gcal_service.make_oauth_state(current_user.id)
    auth_url = gcal_client.build_authorization_url(state)
    return GCalConnectAuthUrl(auth_url=auth_url)


@oauth_callback_router.get("/auth/google/callback")
async def gcal_oauth_callback_route(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Receive Google's redirect, exchange the code, redirect to /settings.

    NEVER reads any ``next`` query param — see module docstring (Pitfall 7).
    """
    if error:
        return RedirectResponse(
            url=f"{settings.frontend_origin}/settings?gcal=error&reason=user_cancelled",
            status_code=302,
        )
    if not code or not state:
        return RedirectResponse(
            url=f"{settings.frontend_origin}/settings?gcal=error&reason=missing", status_code=302
        )
    try:
        user_id = gcal_service.verify_oauth_state(state)
    except ValueError:
        return RedirectResponse(
            url=f"{settings.frontend_origin}/settings?gcal=error&reason=invalid_state",
            status_code=302,
        )
    try:
        await gcal_service.connect(db, user_id, code)
        await db.commit()
    except Exception:
        logger.exception("GCal connect failed user=%s", user_id)
        return RedirectResponse(
            url=f"{settings.frontend_origin}/settings?gcal=error&reason=exchange_failed",
            status_code=302,
        )
    return RedirectResponse(
        url=f"{settings.frontend_origin}/settings?gcal=connected", status_code=302
    )


@router.get("/connection", response_model=GCalConnectionStatus)
async def gcal_connection_status_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    payload = await gcal_service.get_connection_status(db, current_user.id)
    return GCalConnectionStatus(**payload)


@router.delete("/connection", status_code=status.HTTP_204_NO_CONTENT)
async def gcal_disconnect_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await gcal_service.disconnect(db, current_user.id)
    await db.commit()
    return None


@router.get("/calendars", response_model=list[GCalCalendarResponse])
async def gcal_list_calendars_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await gcal_service.list_calendars(db, current_user.id)
    return [
        GCalCalendarResponse(
            id=row.google_calendar_id,
            summary=row.summary,
            access_role=row.access_role,
            is_primary=row.is_primary,
            background_color=row.background_color,
            selected=row.selected,
        )
        for row in rows
    ]


@router.put(
    "/calendars/selection",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def gcal_set_calendar_selection_route(
    payload: GCalCalendarSelection,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await gcal_service.set_selected_calendars(db, current_user.id, payload.calendar_ids)
    await db.commit()
    return None
