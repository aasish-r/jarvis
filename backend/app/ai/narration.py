import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def aggregate_day(db: AsyncSession, user_id: str, day: date) -> dict:
    """Collect confirmed activity for one user-local calendar day."""
    day_start, day_end = await day_bounds(db, user_id, day)
    data: dict = {}

    tasks = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status == "done",
            Task.completed_at >= day_start,
            Task.completed_at < day_end,
        )
    )
    if task_list := list(tasks.scalars().all()):
        data["tasks_completed"] = [
            {"title": task.title, "goal_id": task.goal_id} for task in task_list
        ]

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id,
            PhysicalFitnessLog.date == day,
            PhysicalFitnessLog.status == "confirmed",
        )
    )
    if fitness_list := list(fitness.scalars().all()):
        data["fitness"] = [
            {
                "type": item.log_type,
                "exercise": item.exercise_name,
                "duration": item.duration_minutes,
            }
            for item in fitness_list
        ]

    sleep = await db.execute(
        select(SleepLog).where(
            SleepLog.user_id == user_id, SleepLog.date == day, SleepLog.status == "confirmed"
        )
    )
    if sleep_list := list(sleep.scalars().all()):
        data["sleep"] = [
            {
                "bed_time": str(item.bed_time),
                "wake_time": str(item.wake_time),
                "quality": item.quality_score,
            }
            for item in sleep_list
        ]

    nutrition = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id,
            NutritionLog.date == day,
            NutritionLog.status == "confirmed",
        )
    )
    if nutrition_list := list(nutrition.scalars().all()):
        data["nutrition"] = [
            {"meal_type": item.meal_type, "description": item.description}
            for item in nutrition_list
        ]

    mental = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.user_id == user_id,
            MentalFitnessLog.date == day,
            MentalFitnessLog.status == "confirmed",
        )
    )
    if mental_list := list(mental.scalars().all()):
        data["mental"] = [
            {"type": item.session_type, "mood": item.mood_score, "energy": item.energy_level}
            for item in mental_list
        ]

    try:
        from app.domains.planner.service import list_slots_for_day
        from app.domains.wellbeing.service import summary as wellbeing_summary

        slots = await list_slots_for_day(db, user_id, day)
        focus_blocks = [
            (slot.starts_at, slot.ends_at)
            for slot in slots
            if slot.block_type in {"focus", "task"} and slot.ends_at is not None
        ]
        wellbeing = await wellbeing_summary(db, user_id, day, day, focus_blocks=focus_blocks)
        if wellbeing["totals"]["active_seconds"] > 0:
            digital_entertainment_seconds = sum(
                item["active_seconds"]
                for item in wellbeing["by_category"]
                if item["category"] in {"social", "entertainment"}
            )
            digital_distraction_seconds = sum(
                item.get("distraction_seconds", 0)
                for item in wellbeing.get("focus_block_compliance", [])
            )
            data["wellbeing"] = {
                "digital_entertainment_minutes": digital_entertainment_seconds // 60,
                "digital_distraction_minutes": digital_distraction_seconds // 60,
                "top_distractions": [
                    {"domain": item["domain"], "minutes": item["active_seconds"] // 60}
                    for item in wellbeing["by_domain"][:3]
                ],
            }
    except Exception:
        logger.exception("Failed to load wellbeing context user=%s", user_id)

    return data
