import logging
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.core.time import today as today_helper
from app.domains.goals.models import Goal
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import InsightResponse

logger = logging.getLogger(__name__)


async def compute_insights(
    user_id: str,
    week_start: date,
    db: AsyncSession,
) -> list[InsightResponse]:
    insights: list[InsightResponse] = []
    today_d = await today_helper(db, user_id)
    week_end = week_start + timedelta(days=7)

    # 1. Deferral streaks
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.deferred_count >= 2,
            Task.status.notin_(["done", "skipped"]),
        )
    )
    for task in result.scalars().all():
        severity = "critical" if task.deferred_count >= 4 else "warning"
        insights.append(
            InsightResponse(
                type="deferral_streak",
                severity=severity,
                message=f'"{task.title}" deferred {task.deferred_count} times',
                detail=f"Due {task.due_date}" if task.due_date else None,
                task_id=task.id,
            )
        )

    # 2. Overdue pressure
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status == "scheduled",
            Task.scheduled_date < today_d,
        )
    )
    overdue_tasks = list(result.scalars().all())
    if overdue_tasks:
        oldest_days = max((today_d - t.scheduled_date).days for t in overdue_tasks)
        severity = "critical" if len(overdue_tasks) >= 3 else "warning"
        n = len(overdue_tasks)
        msg = f"{n} task{'s' if n != 1 else ''} overdue"
        detail = f"Oldest is {oldest_days} day{'s' if oldest_days != 1 else ''} late"
        insights.append(
            InsightResponse(
                type="overdue_pressure",
                severity=severity,
                message=msg,
                detail=detail,
            )
        )

    # 3. Effort imbalance
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
            Task.effort_category.isnot(None),
        )
    )
    by_day: dict[date, list[str]] = defaultdict(list)
    for task in result.scalars().all():
        if task.scheduled_date and task.effort_category:
            by_day[task.scheduled_date].append(task.effort_category)

    for day, categories in by_day.items():
        if len(categories) < 2:
            continue
        counts: dict[str, int] = defaultdict(int)
        for c in categories:
            counts[c] += 1
        dominant = max(counts, key=counts.get)  # type: ignore[arg-type]
        if counts[dominant] / len(categories) > 0.8:
            day_name = day.strftime("%A")
            insights.append(
                InsightResponse(
                    type="effort_imbalance",
                    severity="warning",
                    message=f"{day_name} is {counts[dominant]}/{len(categories)} {dominant}",
                    detail="Consider mixing effort types",
                    date=str(day),
                )
            )

    # 4. Goal neglect
    goals_result = await db.execute(
        select(Goal).where(
            Goal.user_id == user_id, Goal.status == "active", Goal.deleted_at.is_(None)
        )
    )
    active_goals = list(goals_result.scalars().all())
    if active_goals:
        tasks_result = await db.execute(
            select(Task.goal_id)
            .where(
                Task.user_id == user_id,
                Task.scheduled_date >= week_start,
                Task.scheduled_date < week_end,
                Task.goal_id.isnot(None),
            )
            .distinct()
        )
        covered_goal_ids = {row[0] for row in tasks_result.all()}
        for goal in active_goals:
            if goal.id not in covered_goal_ids:
                insights.append(
                    InsightResponse(
                        type="goal_neglect",
                        severity="info",
                        message=f'No tasks for "{goal.name}" this week',
                    )
                )

    # 5. Capacity warning
    result = await db.execute(
        select(
            Task.scheduled_date,
            func.sum(Task.estimated_minutes),
        )
        .where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
            Task.estimated_minutes.isnot(None),
        )
        .group_by(Task.scheduled_date)
    )
    for row in result.all():
        sched_date, total_min = row
        if total_min and total_min > 360:
            severity = "critical" if total_min >= 480 else "warning"
            day_name = sched_date.strftime("%A")
            hours = round(total_min / 60, 1)
            insights.append(
                InsightResponse(
                    type="capacity_warning",
                    severity=severity,
                    message=f"{day_name} has {hours}h of task time",
                    detail="Near capacity" if total_min < 480 else "Over capacity",
                    date=str(sched_date),
                )
            )

    # 6. Completion velocity
    seven_days_ago = today_d - timedelta(days=7)
    # TaskEvent.created_at is a stored UTC instant; compare it against the UTC
    # instant of local midnight, not against a local date object.
    seven_days_ago_utc, _ = await day_bounds(db, user_id, seven_days_ago)
    done_result = await db.execute(
        select(func.count())
        .select_from(TaskEvent)
        .where(
            TaskEvent.user_id == user_id,
            TaskEvent.to_status == "done",
            TaskEvent.created_at >= seven_days_ago_utc,
        )
    )
    done_count = done_result.scalar() or 0

    scheduled_result = await db.execute(
        select(func.count())
        .select_from(Task)
        .where(
            Task.user_id == user_id,
            Task.scheduled_date >= seven_days_ago,
            Task.scheduled_date < today_d,
        )
    )
    scheduled_count = scheduled_result.scalar() or 0

    if scheduled_count > 0:
        ratio = done_count / scheduled_count
        severity = "warning" if ratio < 0.3 else "info"
        insights.append(
            InsightResponse(
                type="completion_velocity",
                severity=severity,
                message=f"Completed {done_count} of {scheduled_count} last 7 days",
                detail=f"{round(ratio * 100)}% completion rate",
            )
        )

    logger.info("Computed insights user=%s count=%d", user_id, len(insights))
    return insights
