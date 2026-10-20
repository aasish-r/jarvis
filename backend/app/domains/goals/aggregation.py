"""Goal-level aggregations.

The per-goal task counts served by the ``open_goals`` and ``momentum`` widgets
used to live in ``app/widgets/``. They are goal concerns, so the owning domain
computes them and the widgets only shape the response.
"""

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, to_naive_utc, today
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def list_open_goals(db: AsyncSession, user_id: str) -> list[dict]:
    """Active goals with the count of confirmed tasks created in the last 7 days."""
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today_d = await today(db, user_id)
    week_ago = today_d - timedelta(days=7)
    # Stored timestamps are naive UTC; compare instants, never a date string
    # against a datetime column (#201).
    week_start_utc, _ = await day_bounds(db, user_id, week_ago)
    goal_data = []
    for goal in goals:
        count_result = await db.execute(
            select(func.count())
            .select_from(Task)
            .where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= to_naive_utc(week_start_utc),
            )
        )
        count = count_result.scalar() or 0
        goal_data.append(
            {
                "id": goal.id,
                "name": goal.name,
                "effort_this_week": count,
            }
        )
    return goal_data


async def list_momentum(db: AsyncSession, user_id: str) -> list[dict]:
    """Active goals with the confirmed-task count for each of the last 4 weeks."""
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today_d = await today(db, user_id)
    goal_data = []
    for goal in goals:
        weeks = []
        for w in range(4):
            week_start = today_d - timedelta(days=today_d.weekday() + 7 * w)
            week_end = week_start + timedelta(days=6)
            start_utc, _ = await day_bounds(db, user_id, week_start)
            _, end_utc = await day_bounds(db, user_id, week_end)
            count_result = await db.execute(
                select(func.count())
                .select_from(Task)
                .where(
                    Task.user_id == user_id,
                    Task.goal_id == goal.id,
                    Task.status == "confirmed",
                    Task.created_at >= to_naive_utc(start_utc),
                    Task.created_at < to_naive_utc(end_utc),
                )
            )
            weeks.append(count_result.scalar() or 0)
        goal_data.append({"id": goal.id, "name": goal.name, "weeks": list(reversed(weeks))})
    return goal_data
