from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.profiles.schemas import UserProfileResponse, UserProfileUpdate
from app.domains.profiles.service import ensure_profile, is_complete, update_profile

router = APIRouter(prefix="/api/profile", tags=["profile"])


def _serialize(profile) -> UserProfileResponse:
    return UserProfileResponse(
        user_id=profile.user_id,
        sex_at_birth=profile.sex_at_birth,
        birth_year=profile.birth_year,
        height_cm=profile.height_cm,
        activity_level=profile.activity_level,
        primary_goal_id=profile.primary_goal_id,
        weekly_cheat_meals_limit=profile.weekly_cheat_meals_limit,
        weekly_cheat_workouts_limit=profile.weekly_cheat_workouts_limit,
        is_complete=is_complete(profile),
    )


@router.get("", response_model=UserProfileResponse)
async def get_profile_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await ensure_profile(db, current_user.id)
    return _serialize(profile)


@router.put("", response_model=UserProfileResponse)
async def put_profile_route(
    req: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await ensure_profile(db, current_user.id)
    updated = await update_profile(db, profile, req.model_dump(exclude_unset=True))
    return _serialize(updated)
