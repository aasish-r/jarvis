"""Weight, Food, Sleep and Steps & workouts cards (#555 T2).

Owner-only: a shared viewer gets ``BuiltCards.empty()``. A card exists only when its
kind has data. Every number comes from the same reads the fitness dashboard and the
Assistant use (``fitness.charts``, ``sleep.service``) so Health and the old screens
agree. Sentences are computed from the numbers; there is no model call.
"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.charts import kcal_chart, weight_chart, workout_heatmap
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.goals.measures import count_workouts
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.service import read_sleep_inference
from app.health_page.contract import (
    BuiltCards,
    CardChart,
    ChartPoint,
    FooterItem,
    HealthCard,
    PageScope,
    TodayFigure,
)

FOOD_DAYS = 14
SLEEP_NIGHTS = 14
ACTIVITY_WEEKS = 12
#: No profile target exists for these yet; reference values the card compares against.
SLEEP_TARGET_MINUTES = 450  # 7h30m
FIBER_TARGET_G = 25.0
PROTEIN_G_PER_KG = 1.2
#: Protein "trails" below this share of the target. The Health prompt uses the same rule.
PROTEIN_SHORT_SHARE = 0.85
#: A steps-only day is shown on the heatmap as walking minutes at this pace.
STEPS_PER_MINUTE = 100


def _hm(minutes: float) -> str:
    total = round(minutes)
    return f"{total // 60}h {total % 60:02d}m"


def _logged_days(n: int) -> str:
    return f"{n} logged day" if n == 1 else f"{n} logged days"


async def build_everyday_cards(db: AsyncSession, scope: PageScope) -> BuiltCards:
    if not scope.is_owner:
        return BuiltCards.empty()
    built = BuiltCards.empty()
    for builder in (_weight, _food, _sleep, _activity):
        card, figure = await builder(db, scope.owner_id, scope.today)
        if card is not None:
            built.cards.append(card)
        if figure is not None:
            built.today.append(figure)
    return built


# --- Weight -------------------------------------------------------------------


async def _weight(db: AsyncSession, uid: str, today: date):
    latest = (
        await db.execute(
            select(WeightLog)
            .where(WeightLog.user_id == uid, WeightLog.status == "confirmed")
            .order_by(WeightLog.date.desc(), WeightLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is None:
        return None, None
    series = (await weight_chart(db, uid, "30d", today))["points"]
    points = [ChartPoint(x=p["date"], y=p["weight_kg"]) for p in series]
    if points:
        points[-1].highlight = points[-1].x == today.isoformat()
    value = f"{latest.weight_kg:.1f} kg"
    sentence = None
    if len(series) >= 2:
        change = series[-1]["weight_kg"] - series[0]["weight_kg"]
        days = (date.fromisoformat(series[-1]["date"]) - date.fromisoformat(series[0]["date"])).days
        if abs(change) < 0.05:
            sentence = f"Steady over the last {days} days."
        else:
            verb = "Down" if change < 0 else "Up"
            sentence = f"{verb} {abs(change):.1f} kg over the last {days} days."
    elif series:
        sentence = "One weigh-in in the last 30 days."
    else:
        sentence = f"No weigh-in in the last 30 days; the last was {latest.date.isoformat()}."
    logged_today = latest.date == today
    card = HealthCard(
        key="weight",
        kind="weight",
        title="Weight",
        value=value,
        sentence=sentence,
        chart=CardChart(form="line", range_label="30 days", points=points, unit="kg"),
        # The chart date axis and readout say when; no footer repeats it.
        footer=[],
        empty_line=None if logged_today else "Nothing logged today. Tell Jarvis your weight.",
        last_activity=latest.date,
    )
    figure = TodayFigure(text=f"Weight {value}", card_key="weight") if logged_today else None
    return card, figure


# --- Food ---------------------------------------------------------------------


async def _food(db: AsyncSession, uid: str, today: date):
    start = today - timedelta(days=FOOD_DAYS - 1)
    meals = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == uid,
                    NutritionLog.status == "confirmed",
                    # A skipped meal is not 0 g eaten; it must not drag the averages.
                    NutritionLog.is_skipped.is_(False),
                    NutritionLog.date >= start,
                    NutritionLog.date <= today,
                )
            )
        )
        .scalars()
        .all()
    )
    if not meals:
        ever = await db.scalar(
            select(func.max(NutritionLog.date)).where(
                NutritionLog.user_id == uid, NutritionLog.status == "confirmed"
            )
        )
        if ever is None:
            return None, None
    series = (await kcal_chart(db, uid, "30d", today))["points"][-FOOD_DAYS:]
    target = series[-1]["target"] if series else None
    points = [ChartPoint(x=p["date"], y=p["kcal"] if p["kcal"] > 0 else None) for p in series]
    if points:
        points[-1].highlight = True

    per_day: dict[date, dict[str, float]] = {}
    for m in meals:
        d = per_day.setdefault(m.date, {"protein": 0.0, "fiber": 0.0})
        d["protein"] += m.total_protein_g or 0
        d["fiber"] += m.total_fiber_g or 0
    logged = [p for p in series if p["kcal"] > 0]
    today_kcal = next((p["kcal"] for p in series if p["date"] == today.isoformat()), 0)
    last_activity = max((m.date for m in meals), default=None)

    sentence = None
    footer: list[FooterItem] = []
    if logged:
        protein_avg = sum(per_day[d]["protein"] for d in per_day) / len(per_day)
        fiber_avg = sum(per_day[d]["fiber"] for d in per_day) / len(per_day)
        weight_kg = await db.scalar(
            select(WeightLog.weight_kg)
            .where(WeightLog.user_id == uid, WeightLog.status == "confirmed")
            .order_by(WeightLog.date.desc())
            .limit(1)
        )
        protein_target = round(weight_kg * PROTEIN_G_PER_KG) if weight_kg else None
        protein_short = (
            protein_target is not None and protein_avg < PROTEIN_SHORT_SHARE * protein_target
        )
        protein_txt = f"Protein {protein_avg:.0f} g" + (
            f" of {protein_target} g" if protein_target else ""
        )
        footer.append(
            FooterItem(
                text=f"{protein_txt} · Fiber {fiber_avg:.0f} of {FIBER_TARGET_G:.0f} g (daily avg)",
                link="day_meals",
            )
        )
        if target is not None:
            under = sum(1 for p in logged if p["kcal"] <= target)
            sentence = f"Under target on {under} of {_logged_days(len(logged))}"
            if protein_short and under >= len(logged) / 2:
                sentence += "; protein is the gap, not calories."
            elif under < len(logged) / 2:
                sentence += "; calories run over more often than not."
            else:
                sentence += "."
        else:
            avg = sum(p["kcal"] for p in logged) / len(logged)
            sentence = f"About {avg:,.0f} kcal a day over {_logged_days(len(logged))}."
    else:
        footer.append(FooterItem(text="Nothing logged in the last 14 days", link="day_meals"))
        sentence = "No meals logged in the last 14 days."

    value = f"{today_kcal:,.0f} kcal" if today_kcal else None
    card = HealthCard(
        key="food",
        kind="food",
        title="Food",
        value=value,
        sentence=sentence,
        chart=CardChart(
            form="bars",
            range_label=f"{FOOD_DAYS} days",
            points=points,
            target=target,
            unit="kcal",
        ),
        footer=footer,
        empty_line=None if today_kcal else "Nothing logged today. Tell Jarvis what you ate.",
        last_activity=last_activity,
    )
    figure = None
    if today_kcal:
        text = f"{today_kcal:,.0f}"
        if target:
            text += f" of {target:,.0f}"
        figure = TodayFigure(text=f"{text} kcal", card_key="food")
    return card, figure


# --- Sleep --------------------------------------------------------------------


async def _sleep(db: AsyncSession, uid: str, today: date):
    inference = await read_sleep_inference(db, uid, days=SLEEP_NIGHTS)
    nights = [(n.local_date, n.resolved) for n in inference.nights if n.resolved is not None]
    if not nights:
        return None, None
    hours = [(d, (w.ends_at - w.starts_at).total_seconds() / 60) for d, w in nights]
    points = [ChartPoint(x=d.isoformat(), y=round(m / 60, 2)) for d, m in hours]
    points[-1].highlight = True
    last_date, last_min = hours[-1]
    avg = sum(m for _, m in hours) / len(hours)
    short = sum(1 for _, m in hours if m < SLEEP_TARGET_MINUTES)
    sentence = (
        f"Averaging {_hm(avg)}; short of {_hm(SLEEP_TARGET_MINUTES)} on {short} of "
        f"{len(hours)} nights."
    )
    last_night = inference.nights[-1].local_date if inference.nights else None
    slept_last = last_night == last_date
    value = _hm(last_min)
    card = HealthCard(
        key="sleep",
        kind="sleep",
        title="Sleep",
        value=value,
        sentence=sentence,
        chart=CardChart(
            form="bars",
            range_label=f"{SLEEP_NIGHTS} nights",
            points=points,
            target=SLEEP_TARGET_MINUTES / 60,
            unit="h",
        ),
        # The chart labels the target line; a footer would say it twice.
        footer=[],
        empty_line=None if slept_last else "No sleep for last night. Tell Jarvis when you slept.",
        last_activity=last_date,
    )
    figure = TodayFigure(text=f"Slept {value}", card_key="sleep") if slept_last else None
    return card, figure


# --- Steps & workouts ---------------------------------------------------------


async def _activity(db: AsyncSession, uid: str, today: date):
    heat = (await workout_heatmap(db, uid, ACTIVITY_WEEKS, today))["weeks"]
    start = date.fromisoformat(heat[0]["days"][0]["date"])
    steps_rows = (
        (
            await db.execute(
                select(HealthConnectDailyActivity).where(
                    HealthConnectDailyActivity.user_id == uid,
                    HealthConnectDailyActivity.date >= start,
                    HealthConnectDailyActivity.date <= today,
                )
            )
        )
        .scalars()
        .all()
    )
    steps = {r.date: r.steps for r in steps_rows}
    has_workout = any(d["duration_minutes"] or d["exercise_names"] for w in heat for d in w["days"])
    if not has_workout and not steps:
        ever = await db.scalar(
            select(func.count())
            .select_from(PhysicalFitnessLog)
            .where(PhysicalFitnessLog.user_id == uid, PhysicalFitnessLog.status == "confirmed")
        )
        if not ever:
            return None, None

    points: list[ChartPoint] = []
    active_days = 0
    last_activity: date | None = None
    for col, week in enumerate(heat):
        for row, day in enumerate(week["days"]):
            d = date.fromisoformat(day["date"])
            if d > today:
                continue
            minutes = day["duration_minutes"] or 0
            if not minutes and steps.get(d):
                minutes = round(steps[d] / STEPS_PER_MINUTE)
            if minutes:
                active_days += 1
                last_activity = d
            points.append(
                ChartPoint(
                    x=day["date"],
                    y=float(minutes),
                    row=row,
                    col=col,
                    highlight=d == today,
                )
            )
    week_days = heat[-1]["days"]
    # Counted by the goals' one definition, so a workouts goal and this card agree.
    workouts_week = await count_workouts(db, uid, date.fromisoformat(week_days[0]["date"]), today)
    workout_dates = [
        date.fromisoformat(d["date"]) for w in heat for d in w["days"] if d["exercise_names"]
    ]
    if workout_dates:
        last_activity = max(last_activity or workout_dates[0], max(workout_dates))
    today_workouts = await count_workouts(db, uid, today, today)
    today_steps = steps.get(today)
    total_days = len(points)
    sentence = f"Active on {active_days} of the last {total_days} days."
    value = f"{workouts_week} this week"
    card = HealthCard(
        key="activity",
        kind="activity",
        title="Steps & workouts",
        value=value,
        sentence=sentence,
        chart=CardChart(
            form="heatmap", range_label=f"{ACTIVITY_WEEKS} weeks", points=points, unit="min"
        ),
        footer=[
            FooterItem(
                text=f"{workouts_week} workout{'s' if workouts_week != 1 else ''} this week",
                link="day_workouts",
            )
        ],
        empty_line=(
            None
            if today_workouts or today_steps
            else "Nothing logged today. Tell Jarvis about your workout."
        ),
        last_activity=last_activity,
    )
    figure = None
    if today_steps:
        figure = TodayFigure(text=f"{today_steps:,} steps", card_key="activity")
    elif today_workouts:
        figure = TodayFigure(
            text=f"{today_workouts} workout{'s' if today_workouts != 1 else ''} today",
            card_key="activity",
        )
    return card, figure
