import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.profiles.models import UserProfile

logger = logging.getLogger(__name__)


REQUIRED_FOR_COMPLETE = ("sex_at_birth", "birth_year", "height_cm")


def is_complete(profile: UserProfile) -> bool:
    return all(getattr(profile, f) is not None for f in REQUIRED_FOR_COMPLETE)


async def ensure_profile(db: AsyncSession, user_id: str) -> UserProfile:
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user_id)
        db.add(profile)
        await db.flush()
        logger.info("UserProfile created user=%s", user_id)
    return profile


async def update_profile(db: AsyncSession, profile: UserProfile, data: dict) -> UserProfile:
    for k, v in data.items():
        setattr(profile, k, v)
    await db.flush()
    write_effect(EffectResource.profiles)
    await db.refresh(profile)
    logger.info("UserProfile updated user=%s", profile.user_id)
    return profile
