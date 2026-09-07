"""Fitness chart endpoints: weight (with MA7/weekly downsample), kcal, workout heatmap."""

from datetime import date as date_type
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.tdee import daily_kcal_target
from app.domains.fitness.calories import _derived_duration_from_steps, credited_activity_burn
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import (
    compute_ma7,
    downsample_weekly,
    get_current_weight_kg,
    list_weights_in_range,
)
from app.domains.goals.models import Goal
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.service import MAIN_MEAL_TYPES
from app.domains.profiles.service import ensure_profile

WINDOW_DAYS = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


async def weight_chart(db: AsyncSession, user_id: str, window: str, today: date_type) -> dict:
    days = WINDOW_DAYS[window]
    rows = await list_weights_in_range(db, user_id, today - timedelta(days=days), today)
    if window == "1y":
        weekly = downsample_weekly(rows)
        points = [{"date": d.isoformat(), "weight_kg": w, "ma7": None} for d, w in weekly]
        return {"window": window, "points": points}
    ma7s = compute_ma7(rows)
    return {
        "window": window,
        "points": [
            {"date": r.date.isoformat(), "weight_kg": r.weight_kg, "ma7": ma7s.get(r.date)}
            for r in rows
        ],
    }


async def kcal_chart(db: AsyncSession, user_id: str, window: str, today: date_type) -> dict:
    days = WINDOW_DAYS[window]
    start = today - timedelta(days=days)
    profile = await ensure_profile(db, user_id)
    goal_weight = None
    if profile.primary_goal_id:
        g = (
            await db.execute(select(Goal).where(Goal.id == profile.primary_goal_id))
        ).scalar_one_or_none()
        if g and g.target_value is not None and g.target_unit == "kg":
            goal_weight = g.target_value

    weights = await list_weights_in_range(db, user_id, start, today)
    weight_by_date = {w.date: w.weight_kg for w in weights}

    meals = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date >= start,
                    NutritionLog.date <= today,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    by_date: dict[date_type, float] = {}
    for m in meals:
        by_date[m.date] = by_date.get(m.date, 0) + (m.total_kcal or 0)

    points = []
    cum = 0.0
    cur = start
    # Seed with the user's most recent confirmed weight so past days still get a target
    # when the only weight log is in or after the window.
    last_weight = await get_current_weight_kg(db, user_id)
    while cur <= today:
        if cur in weight_by_date:
            last_weight = weight_by_date[cur]
        target = daily_kcal_target(
            sex=profile.sex_at_birth,
            height_cm=profile.height_cm,
            current_weight_kg=last_weight,
            birth_year=profile.birth_year,
            today=cur,
            goal_weight_kg=goal_weight,
        )
        kcal = by_date.get(cur, 0)
        deficit_day = (target - kcal) if target is not None else None
        if deficit_day is not None:
            cum += deficit_day
        points.append(
            {
                "date": cur.isoformat(),
                "kcal": kcal,
                "target": target,
                "deficit_day": deficit_day,
                "deficit_cum": round(cum, 1),
            }
        )
        cur += timedelta(days=1)
    return {"window": window, "points": points}


async def workout_heatmap(db: AsyncSession, user_id: str, weeks: int, today: date_type) -> dict:
    end = today
    start_monday = end - timedelta(days=end.weekday() + 7 * (weeks - 1))
    rows = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(
                    PhysicalFitnessLog.user_id == user_id,
                    PhysicalFitnessLog.date >= start_monday,
                    PhysicalFitnessLog.date <= end,
                    PhysicalFitnessLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    by_date: dict[date_type, list] = {}
    for r in rows:
        by_date.setdefault(r.date, []).append(r)

    def _effective_minutes(r: PhysicalFitnessLog) -> int:
        # Steps-only walks have no duration_minutes; derive from value+unit so
        # the heatmap reflects movement instead of reading as a rest day.
        if r.duration_minutes and r.duration_minutes > 0:
            return r.duration_minutes
        derived = _derived_duration_from_steps(r.duration_minutes, r.value, r.unit)
        return derived or 0

    weeks_out = []
    for w in range(weeks):
        wstart = start_monday + timedelta(days=7 * w)
        days = []
        for d_offset in range(7):
            d = wstart + timedelta(days=d_offset)
            day_rows = by_date.get(d, [])
            days.append(
                {
                    "date": d.isoformat(),
                    "duration_minutes": sum(_effective_minutes(r) for r in day_rows),
                    "exercise_names": [r.exercise_name for r in day_rows if r.exercise_name],
                }
            )
        # ISO 8601 week label, e.g. "2026-W19" — matches frontend HeatmapWeek.iso_week
        weeks_out.append({"iso_week": wstart.strftime("%G-W%V"), "days": days})
    return {"weeks": weeks_out}


NEAT_BONUS_KCAL = 100  # Flat bonus on any day with at least one input source.


async def deficit_chart(db: AsyncSession, user_id: str, window: str, today: date_type) -> dict:
    """Per-day deficit breakdown.

    For each day in the window, returns:
      diet_savings = max(0, target - eaten)
      diet_surplus = max(0, eaten - target)
      activity_burn = Health Connect active calories + Jarvis-only workout calories
      (or confirmed workout calories + NEAT bonus without Health Connect calories)
      net_deficit  = diet_savings - diet_surplus + activity_burn
      is_empty_day = at least one of breakfast/lunch/dinner is neither
                     logged nor explicitly skipped for that day. Workouts
                     alone do not make a day "tracked".

    Plus a window summary:
      total_kcal     = sum(net_deficit) over non-empty days
      fat_kg         = total_kcal / 7700, or None when |total_kcal| < 1000
      from_diet      = sum(diet_savings - diet_surplus)
      from_workouts  = sum(activity_burn)
    """
    days = WINDOW_DAYS[window]
    start = today - timedelta(days=days)
    profile = await ensure_profile(db, user_id)
    goal_weight = None
    if profile.primary_goal_id:
        g = (
            await db.execute(select(Goal).where(Goal.id == profile.primary_goal_id))
        ).scalar_one_or_none()
        if g and g.target_value is not None and g.target_unit == "kg":
            goal_weight = g.target_value

    weights = await list_weights_in_range(db, user_id, start, today)
    weight_by_date = {w.date: w.weight_kg for w in weights}

    meals = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date >= start,
                    NutritionLog.date <= today,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    eaten_by_date: dict[date_type, float] = {}
    for m in meals:
        eaten_by_date[m.date] = eaten_by_date.get(m.date, 0) + (m.total_kcal or 0)

    main_meals_by_date: dict[date_type, set[str]] = {}
    for m in meals:
        if m.meal_type in MAIN_MEAL_TYPES:
            main_meals_by_date.setdefault(m.date, set()).add(m.meal_type)

    workouts = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(
                    PhysicalFitnessLog.user_id == user_id,
                    PhysicalFitnessLog.date >= start,
                    PhysicalFitnessLog.date <= today,
                    PhysicalFitnessLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    workouts_by_date: dict[date_type, list[PhysicalFitnessLog]] = {}
    for w in workouts:
        workouts_by_date.setdefault(w.date, []).append(w)

    activity_rows = (
        (
            await db.execute(
                select(HealthConnectDailyActivity).where(
                    HealthConnectDailyActivity.user_id == user_id,
                    HealthConnectDailyActivity.date >= start,
                    HealthConnectDailyActivity.date <= today,
                )
            )
        )
        .scalars()
        .all()
    )
    activity_by_date = {row.date: row for row in activity_rows}

    points: list[dict] = []
    total_kcal = 0
    from_diet = 0
    from_workouts = 0
    # Fall back to the most recent confirmed weight (any date) so users whose only weight
    # log is mid- or post-window still get a target for past days. Without this, the chart
    # shows zeros for diet_savings/diet_surplus on every active day before their first
    # in-window weight.
    last_weight = await get_current_weight_kg(db, user_id)
    cur = start
    while cur <= today:
        if cur in weight_by_date:
            last_weight = weight_by_date[cur]
        target = daily_kcal_target(
            sex=profile.sex_at_birth,
            height_cm=profile.height_cm,
            current_weight_kg=last_weight,
            birth_year=profile.birth_year,
            today=cur,
            goal_weight_kg=goal_weight,
        )
        eaten = eaten_by_date.get(cur, 0)
        activity = activity_by_date.get(cur)
        active_calories = activity.active_calories_burned if activity else None
        logged_burn = credited_activity_burn(
            active_calories,
            workouts_by_date.get(cur, []),
            steps=activity.steps if activity else None,
        )
        has_all_main_meals = MAIN_MEAL_TYPES.issubset(main_meals_by_date.get(cur, set()))
        is_empty_day = not has_all_main_meals
        neat_bonus = 0 if is_empty_day or activity else NEAT_BONUS_KCAL
        workout_burn = round(logged_burn + neat_bonus)

        if target is None or is_empty_day:
            diet_savings = 0
            diet_surplus = 0
            net = 0
        else:
            diet_savings = max(0, round(target - eaten))
            diet_surplus = max(0, round(eaten - target))
            net = diet_savings - diet_surplus + workout_burn

        if not is_empty_day:
            total_kcal += net
            from_diet += diet_savings - diet_surplus
            from_workouts += workout_burn

        points.append(
            {
                "date": cur.isoformat(),
                "diet_savings": diet_savings,
                "diet_surplus": diet_surplus,
                "workout_burn": workout_burn if not is_empty_day else 0,
                "net_deficit": net,
                "is_empty_day": is_empty_day,
            }
        )
        cur += timedelta(days=1)

    fat_kg: float | None = None
    if abs(total_kcal) >= 1000:
        fat_kg = round(total_kcal / 7700, 2)

    return {
        "window": window,
        "summary": {
            "total_kcal": total_kcal,
            "fat_kg": fat_kg,
            "from_diet": from_diet,
            "from_workouts": from_workouts,
        },
        "points": points,
    }
