"""Goal-level aggregations.

The per-goal task counts served by the ``open_goals`` and ``momentum`` widgets
used to live in ``app/widgets/``. They are goal concerns, so the owning domain
computes them and the widgets only shape the response.

Effort counts a row once, whichever way it qualifies: a confirmed one-off task
created inside the window, or a completed recurring occurrence whose
``completed_at`` is inside it. The two branches are OR'd over the same row, so a
row can never double-count. Open and Missed occurrences match neither branch, so
a goal-linked habit shows exactly the days the user completed.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, to_naive_utc, today
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


def _effort_conditions(
    user_id: str,
    goal_id: str,
    *,
    start_utc: datetime,
    end_utc: datetime | None = None,
) -> list:
    """The one effort predicate: one-off-created OR occurrence-completed.

    Both branches are scoped to one task row and OR'd, so each row counts once.
    The recurring branch is deliberately limited to rows with a series link and
    ``status == "done"`` — an open occurrence or a system-skipped (Missed) one
    never inflates effort.
    """
    one_off = and_(
        Task.status == "confirmed",
        Task.created_at >= to_naive_utc(start_utc),
    )
    occurrence = and_(
        Task.series_id.is_not(None),
        Task.status == "done",
        Task.completed_at.is_not(None),
        Task.completed_at >= to_naive_utc(start_utc),
    )
    if end_utc is not None:
        one_off = and_(one_off, Task.created_at < to_naive_utc(end_utc))
        occurrence = and_(occurrence, Task.completed_at < to_naive_utc(end_utc))
    return [Task.user_id == user_id, Task.goal_id == goal_id, or_(one_off, occurrence)]


async def _count_effort(
    db: AsyncSession,
    user_id: str,
    goal_id: str,
    *,
    start_utc: datetime,
    end_utc: datetime | None = None,
) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(Task)
        .where(*_effort_conditions(user_id, goal_id, start_utc=start_utc, end_utc=end_utc))
    )
    return result.scalar() or 0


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
        count = await _count_effort(db, user_id, goal.id, start_utc=week_start_utc)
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
            count = await _count_effort(db, user_id, goal.id, start_utc=start_utc, end_utc=end_utc)
            weeks.append(count)
        goal_data.append({"id": goal.id, "name": goal.name, "weeks": list(reversed(weeks))})
    return goal_data
