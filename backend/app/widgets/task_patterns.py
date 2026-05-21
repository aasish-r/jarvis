import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "task_patterns", user_id)
    today_d = await today(db, user_id)
    four_weeks_ago = today_d - timedelta(days=28)

    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status == "done",
            Task.completed_at.isnot(None),
            Task.completed_at >= four_weeks_ago,
        )
    )
    done_tasks = list(result.scalars().all())

    completions_by_day: dict[int, int] = {}
    for t in done_tasks:
        if t.completed_at:
            day = t.completed_at.weekday()
            completions_by_day[day] = completions_by_day.get(day, 0) + 1

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    best_days = sorted(completions_by_day, key=completions_by_day.get, reverse=True)[:3]
    best_day_names = [day_names[d] for d in best_days] if best_days else []

    deferred_result = await db.execute(
        select(func.count()).where(Task.user_id == user_id, Task.deferred_count >= 2)
    )
    frequently_deferred = deferred_result.scalar() or 0

    patterns = []
    if best_day_names:
        patterns.append(f"You complete more tasks on {', '.join(best_day_names)}.")
    if frequently_deferred > 0:
        patterns.append(f"{frequently_deferred} tasks deferred more than twice.")

    return {"patterns": patterns, "completions_by_day": completions_by_day}
