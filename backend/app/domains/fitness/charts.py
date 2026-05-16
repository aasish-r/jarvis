"""Fitness chart endpoints: weight (with MA7/weekly downsample), kcal, workout heatmap."""

from datetime import date as date_type
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.tdee import daily_kcal_target
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import (
    compute_ma7,
    downsample_weekly,
    list_weights_in_range,
)
from app.domains.goals.models import Goal
from app.domains.nutrition.models import NutritionLog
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
    last_weight = None
    while cur <= today:
        if cur in weight_by_date:
            last_weight = weight_by_date[cur]
        target = daily_kcal_target(
            sex=profile.sex_at_birth,
            height_cm=profile.height_cm,
            current_weight_kg=last_weight,
            birth_year=profile.birth_year,
            today=cur,
            activity_level=profile.activity_level,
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
                    "duration_minutes": sum((r.duration_minutes or 0) for r in day_rows),
                    "exercise_names": [r.exercise_name for r in day_rows if r.exercise_name],
                }
            )
        # ISO 8601 week label, e.g. "2026-W19" — matches frontend HeatmapWeek.iso_week
        weeks_out.append({"iso_week": wstart.strftime("%G-W%V"), "days": days})
    return {"weeks": weeks_out}
