import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.settings.models import UserSettings
from app.domains.settings.push import Initiation, allows_initiation

logger = logging.getLogger(__name__)


async def get_or_create(db: AsyncSession, user_id: str) -> UserSettings:
    result = await db.execute(select(UserSettings).where(UserSettings.user_id == user_id))
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
        logger.info("UserSettings created user=%s", user_id)
    return settings


async def get_push_level(db: AsyncSession, user_id: str) -> int:
    """The user's global push level (1–5), creating the defaults row if needed."""
    return (await get_or_create(db, user_id)).push_level


async def may_initiate(db: AsyncSession, user_id: str, initiation: Initiation) -> bool:
    """Whether the user's push level permits this class of unprompted coach contact.

    The one gate every proactive producer calls (#170). It reads the live global
    setting, so changing the setting changes subsequent behaviour.
    """
    return allows_initiation(await get_push_level(db, user_id), initiation)


async def update_settings(db: AsyncSession, settings: UserSettings, data: dict) -> UserSettings:
    for key, value in data.items():
        setattr(settings, key, value)
    await db.flush()
    write_effect(EffectResource.settings)
    logger.info("UserSettings updated user=%s", settings.user_id)
    await db.refresh(settings)
    return settings
