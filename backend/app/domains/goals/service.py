import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.goals.aggregation import detach_goal_tasks
from app.domains.goals.measures import apply_measured_values
from app.domains.goals.models import Goal

logger = logging.getLogger(__name__)

GOAL_STATUSES = ("active", "inactive", "completed")


async def _get_goal_owned_by_user(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
    return result.scalar_one_or_none()


async def _resolve_parent_goal(
    db: AsyncSession,
    user_id: str,
    goal_id: str | None,
) -> Goal | None:
    if goal_id is None:
        return None
    return await _get_goal_owned_by_user(db, user_id, goal_id)


async def _ensure_goal_parent_is_valid(
    db: AsyncSession, goal: Goal | None, user_id: str, parent_goal_id: str | None
) -> Goal | None:
    if parent_goal_id is None:
        return None
    if goal is not None and parent_goal_id == goal.id:
        raise ValueError("goal cannot parent itself")

    parent = await _resolve_parent_goal(db, user_id, parent_goal_id)
    if parent is None:
        raise ValueError("parent goal not found")

    if goal is not None:
        ancestor = parent
        seen: set[str] = {goal.id}
        while ancestor.parent_goal_id is not None:
            if ancestor.parent_goal_id in seen:
                raise ValueError("goal parent cycle detected")
            seen.add(ancestor.id)
            ancestor = await _resolve_parent_goal(db, user_id, ancestor.parent_goal_id)
            if ancestor is None:
                break
        if ancestor is not None and ancestor.id == goal.id:
            raise ValueError("goal parent cycle detected")

    return parent


async def list_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    # Oldest first: the Goals page opens on the first active top-level goal of
    # this order, and progress.summary defaults to the same goal.
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id).order_by(Goal.created_at.asc(), Goal.id.asc())
    )
    goals = list(result.scalars().all())
    await apply_measured_values(db, user_id, goals)
    logger.debug("Listed goals user=%s count=%d", user_id, len(goals))
    return goals


async def get_goal(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
    goal = result.scalar_one_or_none()
    if goal is not None:
        await apply_measured_values(db, user_id, [goal])
    return goal


async def create_goal(db: AsyncSession, user_id: str, data: dict) -> Goal:
    parent_goal_id = data.get("parent_goal_id")
    parent = await _ensure_goal_parent_is_valid(db, None, user_id, parent_goal_id)
    if "life_area" not in data or data.get("life_area") is None:
        data["life_area"] = parent.life_area if parent is not None else "personal"
    goal = Goal(user_id=user_id, **data)
    db.add(goal)
    await db.flush()
    await apply_measured_values(db, user_id, [goal])
    write_effect(EffectResource.goals)
    logger.info("Goal created id=%s user=%s", goal.id, user_id)
    return goal


async def update_goal(db: AsyncSession, goal: Goal, data: dict) -> Goal:
    parent_goal_id = data.get("parent_goal_id", goal.parent_goal_id)
    parent = None
    if "parent_goal_id" in data:
        parent = await _ensure_goal_parent_is_valid(db, goal, goal.user_id, parent_goal_id)
    if ("life_area" not in data or data.get("life_area") is None) and parent is not None:
        data["life_area"] = parent.life_area
    new_status = data.pop("status", None)
    if new_status is not None and new_status not in GOAL_STATUSES:
        raise ValueError(f"unknown status '{new_status}'")
    for key, value in data.items():
        setattr(goal, key, value)
    await db.flush()
    if new_status is not None:
        # The one status path owns `finished_at`.
        await update_goal_status(db, goal, new_status)
    await db.refresh(goal)
    await apply_measured_values(db, goal.user_id, [goal])
    write_effect(EffectResource.goals)
    logger.info("Goal updated id=%s user=%s", goal.id, goal.user_id)
    return goal


async def update_goal_status(db: AsyncSession, goal: Goal, new_status: str) -> Goal:
    if new_status not in GOAL_STATUSES:
        raise ValueError(f"unknown status '{new_status}'")
    was_completed = goal.status == "completed"
    goal.status = new_status
    if new_status == "completed":
        if not was_completed or goal.finished_at is None:
            goal.finished_at = datetime.now(UTC)
    else:
        goal.finished_at = None
    await db.flush()
    await db.refresh(goal)
    await apply_measured_values(db, goal.user_id, [goal])
    write_effect(EffectResource.goals)
    logger.info("Goal status updated id=%s status=%s user=%s", goal.id, new_status, goal.user_id)
    return goal


async def delete_goal(db: AsyncSession, goal: Goal) -> int:
    """Delete the goal and detach its commitments; returns how many kept running."""
    detached = await detach_goal_tasks(db, goal.user_id, goal.id)
    logger.info(
        "Goal deleted id=%s user=%s detached_commitments=%s", goal.id, goal.user_id, detached
    )
    await db.delete(goal)
    await db.flush()
    write_effect(EffectResource.goals)
    write_effect(EffectResource.tasks)
    return detached
