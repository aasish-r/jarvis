"""``/api/health/page``: the Health page read model, its Pin/Hide (#555) and one day (#581)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today
from app.domains.health.access import resolve_health_profile
from app.domains.health.service import can_view_period
from app.domains.settings.service import get_health_page_state, set_health_card_placement
from app.health_page.assemble import assemble_page
from app.health_page.contract import CardPlacement, HealthDayResponse, HealthPageResponse, PageScope
from app.health_page.day import build_day

router = APIRouter(prefix="/api/health/page", tags=["health"])

#: A card key is an everyday key, ``cycle`` or ``condition:<uuid>``.
CARD_KEY_PATTERN = r"^[a-z_]+(:[0-9a-fA-F-]{1,64})?$"


async def _scope(db: AsyncSession, viewer: User, profile_user_id: str | None) -> PageScope:
    try:
        owner = await resolve_health_profile(db, viewer.id, profile_user_id, "view")
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Health profile not found") from None
    return PageScope(
        owner_id=owner.id,
        viewer_id=viewer.id,
        today=await today(db, owner.id),
        period_visible=await can_view_period(db, viewer.id, owner.id),
    )


@router.get("", response_model=HealthPageResponse)
async def get_health_page_route(
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HealthPageResponse:
    scope = await _scope(db, current_user, profile_user_id)
    state = await get_health_page_state(db, current_user.id)
    placement = state.get("profiles", {}).get(scope.owner_id, {})
    return await assemble_page(db, scope, placement)


@router.get("/day", response_model=HealthDayResponse)
async def get_health_day_route(
    day: date | None = None,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HealthDayResponse:
    """The Day card under the week strip. ``day`` defaults to the record's today."""
    scope = await _scope(db, current_user, profile_user_id)
    picked = day or scope.today
    if picked > scope.today:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="day is in the future")
    return await build_day(db, scope, picked)


@router.put("/cards/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def place_health_card_route(
    body: CardPlacement,
    key: str = Path(pattern=CARD_KEY_PATTERN, max_length=80),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Pin to top / Hide one card. The arrangement is the viewer's own, per record."""
    scope = await _scope(db, current_user, profile_user_id)
    await set_health_card_placement(
        db, current_user.id, scope.owner_id, key, pinned=body.pinned, hidden=body.hidden
    )
    await db.commit()
