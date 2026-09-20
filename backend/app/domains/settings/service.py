import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.settings.models import UserSettings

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


async def update_settings(db: AsyncSession, settings: UserSettings, data: dict) -> UserSettings:
    for key, value in data.items():
        setattr(settings, key, value)
    await db.flush()
    write_effect(EffectResource.settings)
    logger.info("UserSettings updated user=%s", settings.user_id)
    await db.refresh(settings)
    return settings


async def begin_telegram_link(db: AsyncSession, user_id: str) -> str:
    """Mint a one-time Telegram deep-link token and declare the settings Effect."""
    from app.domains.telegram.linking import generate_link_token

    token = await generate_link_token(db, user_id)
    write_effect(EffectResource.settings)
    return token
