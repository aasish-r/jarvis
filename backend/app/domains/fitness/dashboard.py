"""Fitness dashboard aggregation: weight, kcal, workout, cheat budget, meals."""

import logging
from datetime import date as date_type
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.tdee import daily_kcal_target
from app.domains.fitness.calories import credited_activity_burn
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import compute_ma7, list_weights_in_range
from app.domains.goals.models import Goal
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.service import MAIN_MEAL_TYPES
from app.domains.profiles.service import ensure_profile

logger = logging.getLogger(__name__)


async def build_dashboard(db: AsyncSession, user_id: str, day: date_type) -> dict:
    profile = await ensure_profile(db, user_id)
    week_start = day - timedelta(days=day.weekday())  # Monday
    activity = await db.scalar(
        select(HealthConnectDailyActivity).where(
            HealthConnectDailyActivity.user_id == user_id, HealthConnectDailyActivity.date == day
        )
    )

    # weight: latest <= day; ma7 from last 7 confirmed logs
    recent = await list_weights_in_range(db, user_id, day - timedelta(days=30), day)
    today_weight = next((r for r in reversed(recent) if r.date <= day), None)
    weight_block = None
    if today_weight is not None:
        seven_days_ago = day - timedelta(days=7)
        prior = next((r for r in reversed(recent) if r.date <= seven_days_ago), None)
        change_7d = today_weight.weight_kg - prior.weight_kg if prior else None
        ma7 = compute_ma7(recent).get(today_weight.date)
        weight_block = {
            "weight_kg": today_weight.weight_kg,
            "change_7d": change_7d,
            "ma7_kg": ma7,
        }

    # kcal — eager-load ingredients so we can compute ingredient_count without
    # an N+1 over today's meals when serializing the response below.
    today_meals = (
        (
            await db.execute(
                select(NutritionLog)
                .options(selectinload(NutritionLog.ingredients))
                .where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date == day,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    consumed = sum((m.total_kcal or 0) for m in today_meals)
    protein_today = sum((m.total_protein_g or 0) for m in today_meals)
    carbs_today = sum((m.total_carbs_g or 0) for m in today_meals)
    fat_today = sum((m.total_fat_g or 0) for m in today_meals)
    fiber_today = sum((m.total_fiber_g or 0) for m in today_meals)

    goal_weight: float | None = None
    if profile.primary_goal_id:
        g = (
            await db.execute(select(Goal).where(Goal.id == profile.primary_goal_id))
        ).scalar_one_or_none()
        if g and g.target_value is not None and g.target_unit == "kg":
            goal_weight = g.target_value

    # workout
    today_workouts = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(
                    PhysicalFitnessLog.user_id == user_id,
                    PhysicalFitnessLog.date == day,
                    PhysicalFitnessLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    workout_block = None
    workout_burn = sum((w.calories_burned or 0) for w in today_workouts)
    active_calories = activity.active_calories_burned if activity else None
    activity_burn = credited_activity_burn(
        active_calories, today_workouts, steps=activity.steps if activity else None
    )
    if today_workouts:
        workout_block = {
            "minutes_today": sum((w.duration_minutes or 0) for w in today_workouts),
            "calories_burned": round(workout_burn, 1),
            "exercise_names": [w.exercise_name for w in today_workouts if w.exercise_name],
        }

    target = daily_kcal_target(
        sex=profile.sex_at_birth,
        height_cm=profile.height_cm,
        current_weight_kg=today_weight.weight_kg if today_weight else None,
        birth_year=profile.birth_year,
        today=day,
        goal_weight_kg=goal_weight,
    )
    main_meals_today = {m.meal_type for m in today_meals if m.meal_type in MAIN_MEAL_TYPES}
    has_all_main_meals_today = MAIN_MEAL_TYPES.issubset(main_meals_today)
    deficit_today = (
        (target + activity_burn - consumed)
        if (target is not None and has_all_main_meals_today)
        else None
    )

    week_meals = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date >= week_start,
                    NutritionLog.date <= day,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    if target is not None:
        # Only days where all 3 main meals are tracked (logged or skipped) contribute.
        main_meals_by_date: dict[date_type, set[str]] = {}
        for m in week_meals:
            if m.meal_type in MAIN_MEAL_TYPES:
                main_meals_by_date.setdefault(m.date, set()).add(m.meal_type)
        eaten_by_date: dict[date_type, float] = {}
        for m in week_meals:
            eaten_by_date[m.date] = eaten_by_date.get(m.date, 0) + (m.total_kcal or 0)
        deficit_week_cum = sum(
            target - eaten_by_date.get(d, 0)
            for d, types in main_meals_by_date.items()
            if MAIN_MEAL_TYPES.issubset(types)
        )
    else:
        deficit_week_cum = 0
    weekly_deficit_needed = (
        (goal_weight - today_weight.weight_kg) if goal_weight and today_weight else 0
    )
    deficit_week_needed = (
        abs(weekly_deficit_needed) * 7700 / 1 if goal_weight and today_weight else None
    )

    # cheat budget — count this week's confirmed cheat meals
    cheat_meals_used = sum(1 for m in week_meals if m.is_cheat_meal)
    workouts_skipped_used = 0  # placeholder — skip-event logic deferred

    return {
        "date": day.isoformat(),
        "weight": weight_block,
        "kcal": {
            "consumed": round(consumed, 1),
            "target": round(target, 1) if target is not None else None,
            "deficit_today": round(deficit_today, 1) if deficit_today is not None else None,
            "deficit_week_cum": round(deficit_week_cum, 1) if target is not None else 0,
            "deficit_week_needed": (
                round(deficit_week_needed, 1) if deficit_week_needed is not None else None
            ),
            "protein_g": round(protein_today, 1),
            "carbs_g": round(carbs_today, 1),
            "fat_g": round(fat_today, 1),
            "fiber_g": round(fiber_today, 1),
        },
        "workout": workout_block,
        "activity_burn": (round(activity_burn, 1) if activity or today_workouts else None),
        "activity": (
            {
                "steps": activity.steps,
                "active_calories_burned": activity.active_calories_burned,
                "source_label": activity.source_label,
            }
            if activity
            else None
        ),
        "cheat_budget": {
            "meals_used": cheat_meals_used,
            "meals_limit": profile.weekly_cheat_meals_limit,
            "workouts_skipped_used": workouts_skipped_used,
            "workouts_skipped_limit": profile.weekly_cheat_workouts_limit,
            "week_start": week_start.isoformat(),
        },
        "meals": [
            {
                "id": m.id,
                "meal_type": m.meal_type,
                "meal_name": m.meal_name,
                "total_kcal": m.total_kcal,
                "consumed_at_time": (
                    m.consumed_at_time.isoformat() if m.consumed_at_time else None
                ),
                "ingredient_count": len(m.ingredients),
                "is_cheat_meal": m.is_cheat_meal,
                "is_skipped": m.is_skipped,
            }
            for m in today_meals
        ],
        "workouts": [
            {
                "id": w.id,
                "log_type": w.log_type,
                "exercise_name": w.exercise_name,
                "duration_minutes": w.duration_minutes,
                "calories_burned": w.calories_burned,
                "calorie_source": w.calorie_source,
                "notes": w.notes,
                "source_kind": w.source_kind,
                "source_label": w.source_label,
                "started_at": (
                    f"{w.started_at.isoformat()}Z"
                    if w.started_at and w.source_kind == "health_connect"
                    else w.started_at.isoformat()
                    if w.started_at
                    else None
                ),
            }
            for w in today_workouts
        ],
    }
