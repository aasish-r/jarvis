import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LiteLLMClient
from app.ai.prompts import narration_prompt
from app.ai.schemas import NarrationResult
from app.config import settings
from app.core.time import day_bounds
from app.core.time import today as today_helper
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.goals.models import Goal, GoalProgress
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.settings.service import get_or_create
from app.domains.sleep.models import SleepLog
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def _aggregate_today(db: AsyncSession, user_id: str) -> dict:
    today_d = await today_helper(db, user_id)
    # Today-window in UTC for `updated_at` comparisons (the column is UTC-stored).
    today_start, _ = await day_bounds(db, user_id, today_d)
    data: dict = {}

    tasks = await db.execute(
        select(Task).where(
            Task.user_id == user_id, Task.status == "confirmed", Task.updated_at >= today_start
        )
    )
    task_list = list(tasks.scalars().all())
    if task_list:
        data["tasks_completed"] = [{"title": t.title, "goal_id": t.goal_id} for t in task_list]

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id,
            PhysicalFitnessLog.date == today_d,
            PhysicalFitnessLog.status == "confirmed",
        )
    )
    fitness_list = list(fitness.scalars().all())
    if fitness_list:
        data["fitness"] = [
            {"type": f.log_type, "exercise": f.exercise_name, "duration": f.duration_minutes}
            for f in fitness_list
        ]

    sleep = await db.execute(
        select(SleepLog).where(
            SleepLog.user_id == user_id, SleepLog.date == today_d, SleepLog.status == "confirmed"
        )
    )
    sleep_list = list(sleep.scalars().all())
    if sleep_list:
        data["sleep"] = [
            {"bed_time": str(s.bed_time), "wake_time": str(s.wake_time), "quality": s.quality_score}
            for s in sleep_list
        ]

    nutrition = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id,
            NutritionLog.date == today_d,
            NutritionLog.status == "confirmed",
        )
    )
    nutrition_list = list(nutrition.scalars().all())
    if nutrition_list:
        data["nutrition"] = [
            {"meal_type": n.meal_type, "description": n.description} for n in nutrition_list
        ]

    mental = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.user_id == user_id,
            MentalFitnessLog.date == today_d,
            MentalFitnessLog.status == "confirmed",
        )
    )
    mental_list = list(mental.scalars().all())
    if mental_list:
        data["mental"] = [
            {"type": m.session_type, "mood": m.mood_score, "energy": m.energy_level}
            for m in mental_list
        ]

    # Wellbeing enrichment (V3): late-bound import so V1-only deployments and
    # users without the extension hit zero new code paths. Skip silently when
    # the user has no browsing data today (active_seconds == 0).
    try:
        from app.domains.wellbeing.service import summary as wellbeing_summary

        ws = await wellbeing_summary(db, user_id, today_d, today_d)
        if ws["totals"]["active_seconds"] > 0:
            data["wellbeing"] = {
                "active_minutes": ws["totals"]["active_seconds"] // 60,
                "top_distractions": [
                    {"domain": d["domain"], "minutes": d["active_seconds"] // 60}
                    for d in ws["by_domain"][:3]
                ],
            }
    except Exception:
        logger.exception("Failed to load wellbeing context user=%s", user_id)

    return data


async def _build_tending(db: AsyncSession, user_id: str) -> list[dict]:
    today_d = await today_helper(db, user_id)
    week_ago_date = today_d - timedelta(days=7)
    # UTC instant marking the start of `week_ago_date` in the user's local tz —
    # used for the `Task.created_at` (UTC datetime) comparison.
    week_ago_dt, _ = await day_bounds(db, user_id, week_ago_date)
    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = list(goals_result.scalars().all())

    tending = []
    for goal in goals:
        task_count_result = await db.execute(
            select(func.count())
            .select_from(Task)
            .where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= week_ago_dt,
            )
        )
        task_count = task_count_result.scalar() or 0

        progress_count_result = await db.execute(
            select(func.count())
            .select_from(GoalProgress)
            .where(
                GoalProgress.user_id == user_id,
                GoalProgress.goal_id == goal.id,
                GoalProgress.date >= week_ago_date,
            )
        )
        progress_count = progress_count_result.scalar() or 0

        parts = []
        if task_count > 0:
            parts.append(f"{task_count} task{'s' if task_count != 1 else ''} completed")
        if progress_count > 0:
            parts.append(f"{progress_count} progress update{'s' if progress_count != 1 else ''}")

        if parts:
            tending.append(
                {
                    "goal_id": goal.id,
                    "goal_name": goal.name,
                    "effort_summary": ", ".join(parts) + " this week",
                }
            )
    return tending


async def generate_today(db: AsyncSession, user_id: str, user_name: str) -> dict:
    user_settings = await get_or_create(db, user_id)
    push_level = user_settings.push_level

    today_data = await _aggregate_today(db, user_id)
    logger.info("Narration data aggregated user=%s domains=%d", user_id, len(today_data))
    tending = await _build_tending(db, user_id)
    logger.info("Narration tending goals=%d user=%s", len(tending), user_id)

    llm = LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key)
    system, user = narration_prompt(user_name, push_level, today_data, None)

    logger.info("Generating narration user=%s push_level=%s", user_id, push_level)
    try:
        narration = await llm.complete(user, response_model=NarrationResult, system_prompt=system)
        await log_llm_call(
            db, user_id, "narration", "today page", narration.model_dump(), settings.llm_model
        )
    except Exception:
        logger.exception("Narration LLM call failed")
        narration = NarrationResult(
            greeting=f"Good evening, {user_name}.",
            narration="Jarvis is having trouble thinking right now.",
            affirmation="",
            question="",
        )

    return {
        "greeting": narration.greeting,
        "narration": narration.narration,
        "affirmation": narration.affirmation,
        "question": narration.question,
        "tending": tending,
    }
