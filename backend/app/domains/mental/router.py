"""HTTP surface for the mental domain, mounted at ``/api/mental``.

The focus read models, the Focus page's week read and target offer, and the
device-token pause routes (#557). Routes whose implementation has not landed
answer 501: the stubs raise ``NotImplementedError``.
"""

import logging
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.core.time import today as user_today
from app.domains.mental import focus_week, pause
from app.domains.mental.schemas import (
    FocusDashboardResponse,
    FocusDayResponse,
    FocusOverviewResponse,
    FocusPeriod,
    FocusTargetAcceptRequest,
    FocusTargetAcceptResponse,
    FocusWeekResponse,
    PauseContextResponse,
    PauseRequest,
    PauseResponse,
)
from app.domains.mental.service import get_focus_dashboard, get_focus_overview
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mental", tags=["mental"])


def _not_implemented(what: str) -> HTTPException:
    logger.info("Mental route not implemented yet: %s", what)
    return HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=f"{what} is not available yet"
    )


@router.get("/focus-dashboard", response_model=FocusDashboardResponse)
async def focus_dashboard_route(
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_dashboard(db, current_user.id, date)


@router.get("/focus-overview", response_model=FocusOverviewResponse)
async def focus_overview_route(
    date: Date,
    weeks: int = Query(default=2, ge=1, le=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_overview(db, current_user.id, date, weeks=weeks)


@router.get("/focus-week", response_model=FocusWeekResponse)
async def focus_week_route(
    start: Date | None = Query(default=None),
    period: FocusPeriod = Query(default="week"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FocusWeekResponse:
    """The Focus page for the week or month containing ``start`` (default: today)."""
    day = start or await user_today(db, current_user.id)
    try:
        return await focus_week.get_focus_week(db, current_user.id, day, period)
    except NotImplementedError:
        raise _not_implemented("Focus week") from None


@router.get("/focus-day", response_model=FocusDayResponse)
async def focus_day_route(
    date: Date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FocusDayResponse:
    """The Focus Day view for one local day (default: today); any past day works."""
    day = date or await user_today(db, current_user.id)
    return await focus_week.get_focus_day(db, current_user.id, day)


@router.post("/target/accept", response_model=FocusTargetAcceptResponse)
async def accept_target_route(
    payload: FocusTargetAcceptRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FocusTargetAcceptResponse:
    """Accept the offered 15-minute raise or step-down: edits the Memory rule."""
    try:
        result = await focus_week.accept_target(db, current_user.id, payload)
    except NotImplementedError:
        raise _not_implemented("Target offer") from None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    # The rule lives in memory; the Focus page's target strip reads it through mental.
    write_effect(EffectResource.memory)
    write_effect(EffectResource.mental)
    await db.commit()
    return result


@router.get("/pause/context", response_model=PauseContextResponse)
async def pause_context_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
) -> PauseContextResponse:
    """Device-token: the running focus window, today's windows and what pauses."""
    try:
        return await pause.pause_context(db, device)
    except NotImplementedError:
        raise _not_implemented("Pause context") from None


@router.post("/pause", response_model=PauseResponse)
async def record_pause_route(
    payload: PauseRequest,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
) -> PauseResponse:
    """Device-token: record the owner's choice at a pause; reply and theme for an answer."""
    try:
        result = await pause.record_pause(db, device, payload)
    except NotImplementedError:
        raise _not_implemented("Pause") from None
    write_effect(EffectResource.mental)
    await db.commit()
    return result
