import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.view_summaries import with_summary
from app.core.auth.dependencies import get_current_user, get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.domains.settings.schemas import UserSettingsResponse, UserSettingsUpdate
from app.domains.settings.service import get_or_create, update_settings
from app.domains.settings.surfaces import SURFACE_VIEW_TITLES, normalize_surfaces

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=UserSettingsResponse)
async def get_settings_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await get_or_create(db, current_user.id)
    return UserSettingsResponse.model_validate(settings)


@router.patch("", response_model=UserSettingsResponse)
async def update_settings_route(
    req: UserSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug("Settings update user=%s", current_user.id)
    settings = await get_or_create(db, current_user.id)
    updated = await update_settings(db, settings, req.model_dump(exclude_unset=True))
    await db.commit()
    return UserSettingsResponse.model_validate(updated)


@router.get("/home-screens")
async def home_screens_route(
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    """The views added to Home (screens 2+) for the phone, each with its ``summary``.

    Accepts a paired device token. Home's screen 1 (Today) is not stored.
    """
    settings = await get_or_create(db, current_user.id)
    await db.commit()
    screens = normalize_surfaces(settings.surfaces)["home"]
    return {
        "screens": [
            [
                {
                    "view_id": entry["view_id"],
                    "props": entry["props"],
                    **with_summary(
                        {
                            "component_id": entry["view_id"],
                            "title": SURFACE_VIEW_TITLES.get(entry["view_id"], entry["view_id"]),
                            "params": entry["props"],
                        }
                    ),
                }
                for entry in screen
            ]
            for screen in screens
        ]
    }
