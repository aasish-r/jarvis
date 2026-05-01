from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.settings.models import UserSettings


async def get_or_create(db: AsyncSession, user_id: str) -> UserSettings:
    result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
    return settings


async def update_settings(db: AsyncSession, settings: UserSettings, data: dict) -> UserSettings:
    for key, value in data.items():
        setattr(settings, key, value)
    await db.flush()
    await db.refresh(settings)
    return settings
