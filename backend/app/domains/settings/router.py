import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.settings.schemas import UserSettingsResponse, UserSettingsUpdate
from app.domains.settings.service import get_or_create, update_settings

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
