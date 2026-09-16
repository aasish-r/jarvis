import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.effects import emit_effect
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


@router.post("/telegram/link")
async def telegram_link_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.config import settings as app_settings
    from app.domains.telegram.linking import generate_link_token

    if not app_settings.telegram_bot_token:
        raise HTTPException(status_code=501, detail="Telegram not configured")
    token = await generate_link_token(db, current_user.id)
    emit_effect("settings")
    await db.commit()
    bot_username = app_settings.telegram_bot_username
    deep_link = f"https://t.me/{bot_username}?start={token}"
    return {"deep_link": deep_link, "token": token}


@router.post("/telegram/unlink")
async def telegram_unlink_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await get_or_create(db, current_user.id)
    await update_settings(db, settings, {"telegram_chat_id": None})
    await db.commit()
    return {"unlinked": True}
