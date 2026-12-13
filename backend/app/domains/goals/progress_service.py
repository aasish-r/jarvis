from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.goals.models import GoalProgress


async def list_progress(db: AsyncSession, user_id: str, goal_id: str) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.goal_id == goal_id,
            GoalProgress.deleted_at.is_(None),
        )
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def list_progress_since(db: AsyncSession, user_id: str, since: date) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.date >= since,
            GoalProgress.deleted_at.is_(None),
        )
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def create_progress(db: AsyncSession, user_id: str, goal_id: str, data: dict) -> GoalProgress:
    progress = GoalProgress(user_id=user_id, goal_id=goal_id, **data)
    db.add(progress)
    await db.flush()
    write_effect(EffectResource.goals)
    write_effect(EffectResource.progress)
    return progress


async def _owned_progress(
    db: AsyncSession, user_id: str, goal_id: str, progress_id: str
) -> GoalProgress | None:
    result = await db.execute(
        select(GoalProgress).where(
            GoalProgress.id == progress_id,
            GoalProgress.user_id == user_id,
            GoalProgress.goal_id == goal_id,
        )
    )
    return result.scalar_one_or_none()


async def delete_progress(db: AsyncSession, user_id: str, goal_id: str, progress_id: str) -> bool:
    """Soft-delete one progress note (#576). ``False`` when it is not there to delete."""
    progress = await _owned_progress(db, user_id, goal_id, progress_id)
    if progress is None or progress.deleted_at is not None:
        return False
    progress.deleted_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.goals)
    write_effect(EffectResource.progress)
    return True


async def restore_progress(
    db: AsyncSession, user_id: str, goal_id: str, progress_id: str
) -> GoalProgress | None:
    """Undo ``delete_progress``. ``None`` when there is no such note."""
    progress = await _owned_progress(db, user_id, goal_id, progress_id)
    if progress is None:
        return None
    progress.deleted_at = None
    await db.flush()
    await db.refresh(progress)
    write_effect(EffectResource.goals)
    write_effect(EffectResource.progress)
    return progress
