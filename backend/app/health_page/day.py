"""The Day card's read: everything logged on one day, and its week strip (#581).

``build_day`` answers ``GET /api/health/page/day``. The week strip is the 7 days
ending on ``today - 7k`` (k = whole weeks between the day and today), so paging
by a week keeps the current week ending today.
"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.health.models import HealthIssue, HealthOccurrence, MenstrualCycle
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.service import read_sleep_inference
from app.health_page.contract import (
    CONDITION_PREFIX,
    DayEpisode,
    DayPill,
    EverydayKind,
    HealthDayResponse,
    PageScope,
)

WEEK_DAYS = 7


def week_of(day: date, today: date) -> list[date]:
    """The 7 strip days containing ``day``; the newest is ``today`` minus whole weeks."""
    end = today - timedelta(days=WEEK_DAYS * ((today - day).days // WEEK_DAYS))
    return [end - timedelta(days=offset) for offset in range(WEEK_DAYS - 1, -1, -1)]


SLEEP_CARD_NIGHTS = 14
#: An imported period with no end yet counts as ongoing for at most this many days.
OPEN_PERIOD_MAX_DAYS = 10


async def _episodes_by_day(
    db: AsyncSession, owner_id: str, week: list[date]
) -> dict[date, list[DayEpisode]]:
    """Episodes overlapping each strip day, under the surviving issue's card key.

    Soft-deleted conditions are skipped (also when a merge leads to one). One range
    query for the week, then spread over the days it covers.
    """
    issues = {
        issue.id: issue
        for issue in (
            await db.execute(select(HealthIssue).where(HealthIssue.user_id == owner_id))
        ).scalars()
    }

    def surviving(issue_id: str) -> HealthIssue | None:
        seen: set[str] = set()
        issue = issues.get(issue_id)
        while issue is not None and issue.merged_into_id and issue.id not in seen:
            seen.add(issue.id)
            issue = issues.get(issue.merged_into_id)
        return issue if issue is not None and issue.deleted_at is None else None

    first, last = week[0], week[-1]
    rows = (
        await db.execute(
            select(HealthOccurrence)
            .where(
                HealthOccurrence.user_id == owner_id,
                HealthOccurrence.start_date <= last,
                func.coalesce(HealthOccurrence.end_date, HealthOccurrence.start_date) >= first,
            )
            .order_by(HealthOccurrence.start_date, HealthOccurrence.created_at)
        )
    ).scalars()
    found: dict[date, list[DayEpisode]] = {d: [] for d in week}
    for row in rows:
        issue = surviving(row.issue_id)
        if issue is None:
            continue
        end = row.end_date or row.start_date
        for day in week:
            if row.start_date <= day <= end:
                found[day].append(
                    DayEpisode(
                        issue_id=issue.id,
                        title=issue.display_name,
                        severity=row.severity,
                        card_key=f"{CONDITION_PREFIX}{issue.id}",
                    )
                )
    return found


async def _cycle_days(
    db: AsyncSession, owner_id: str, week: list[date], today: date
) -> dict[date, str]:
    """ "Period · day N" for each strip day inside an imported period."""
    rows = (
        await db.execute(
            select(MenstrualCycle.start_date, MenstrualCycle.end_date).where(
                MenstrualCycle.user_id == owner_id,
                MenstrualCycle.start_date <= week[-1],
                (MenstrualCycle.end_date.is_(None)) | (MenstrualCycle.end_date >= week[0]),
            )
        )
    ).all()
    lines: dict[date, str] = {}
    for start, end in sorted(rows):
        # An open period (no end yet) runs until today, as Health Connect reads it,
        # capped so a never-closed old import doesn't fill every later day.
        last_day = end or min(today, start + timedelta(days=OPEN_PERIOD_MAX_DAYS - 1))
        for day in week:
            if start <= day <= last_day:
                lines[day] = f"Period · day {(day - start).days + 1}"
    return lines


async def build_day(db: AsyncSession, scope: PageScope, day: date) -> HealthDayResponse:
    week = week_of(day, scope.today)
    owner = scope.owner_id
    episodes = await _episodes_by_day(db, owner, week)
    cycle = await _cycle_days(db, owner, week, scope.today) if scope.period_visible else {}
    logged = {d: bool(episodes[d]) or d in cycle for d in week}
    response = HealthDayResponse(
        owner_id=owner,
        date=day,
        today=scope.today,
        week=[],
        episodes=episodes[day],
        cycle_line=cycle.get(day),
    )
    if scope.is_owner:
        await _fill_everyday(db, scope, week, day, logged, response)
    response.week = [DayPill(date=d, logged=logged[d]) for d in week]
    return response


async def _fill_everyday(
    db: AsyncSession,
    scope: PageScope,
    week: list[date],
    day: date,
    logged: dict[date, bool],
    response: HealthDayResponse,
) -> None:
    uid = scope.owner_id
    first, last = week[0], week[-1]

    # Meals: confirmed and not skipped, as the Food card reads them.
    meals = (
        await db.execute(
            select(
                NutritionLog.date,
                func.sum(NutritionLog.total_kcal),
                func.sum(NutritionLog.total_protein_g),
            )
            .where(
                NutritionLog.user_id == uid,
                NutritionLog.status == "confirmed",
                NutritionLog.is_skipped.is_(False),
                NutritionLog.date >= first,
                NutritionLog.date <= last,
            )
            .group_by(NutritionLog.date)
        )
    ).all()
    for meal_day, kcal, protein in meals:
        logged[meal_day] = True
        if meal_day == day:
            response.kcal = round(kcal or 0, 1)
            response.protein_g = round(protein or 0, 1)

    # Sleep: the night that ended that morning, resolved (manual wins over inferred).
    # Bounded to the strip: the Sleep card's 14 nights ending on the strip's last
    # day, so paging far back costs the same as this week.
    inference = await read_sleep_inference(db, uid, days=SLEEP_CARD_NIGHTS, until=last)
    resolved = {n.local_date: n.resolved for n in inference.nights if n.resolved is not None}
    for night_day, window in resolved.items():
        if first <= night_day <= last:
            logged[night_day] = True
        if night_day == day:
            response.sleep_minutes = round((window.ends_at - window.starts_at).total_seconds() / 60)

    # Steps.
    for step_day, steps in (
        await db.execute(
            select(HealthConnectDailyActivity.date, HealthConnectDailyActivity.steps).where(
                HealthConnectDailyActivity.user_id == uid,
                HealthConnectDailyActivity.date >= first,
                HealthConnectDailyActivity.date <= last,
            )
        )
    ).all():
        if steps and steps > 0:
            logged[step_day] = True
            if step_day == day:
                response.steps = int(steps)

    # Workouts: a confirmed fitness log that is not a steps-only walk (goals.measures).
    workout_days = (
        await db.execute(
            select(PhysicalFitnessLog.date)
            .where(
                PhysicalFitnessLog.user_id == uid,
                PhysicalFitnessLog.status == "confirmed",
                func.lower(func.coalesce(PhysicalFitnessLog.unit, "")) != "steps",
                PhysicalFitnessLog.date >= first,
                PhysicalFitnessLog.date <= last,
            )
            .distinct()
        )
    ).scalars()
    for workout_day in workout_days:
        logged[workout_day] = True

    # Weight: the latest confirmed weigh-in of each day.
    weigh_ins = (
        await db.execute(
            select(WeightLog.date, WeightLog.weight_kg)
            .where(
                WeightLog.user_id == uid,
                WeightLog.status == "confirmed",
                WeightLog.date >= first,
                WeightLog.date <= last,
            )
            .order_by(WeightLog.created_at)
        )
    ).all()
    for weigh_day, kg in weigh_ins:
        logged[weigh_day] = True
        if weigh_day == day:
            response.weight_kg = kg

    # Kinds with a card: the Day card names each one that has nothing that day.
    kinds: list[EverydayKind] = []
    if await db.scalar(
        select(WeightLog.id)
        .where(WeightLog.user_id == uid, WeightLog.status == "confirmed")
        .limit(1)
    ):
        kinds.append("weight")
    if await db.scalar(
        select(NutritionLog.id)
        .where(NutritionLog.user_id == uid, NutritionLog.status == "confirmed")
        .limit(1)
    ):
        kinds.append("food")
    if resolved:
        kinds.append("sleep")
    has_steps = await db.scalar(
        select(HealthConnectDailyActivity.id)
        .where(HealthConnectDailyActivity.user_id == uid)
        .limit(1)
    )
    has_fitness = await db.scalar(
        select(PhysicalFitnessLog.id)
        .where(PhysicalFitnessLog.user_id == uid, PhysicalFitnessLog.status == "confirmed")
        .limit(1)
    )
    if has_steps or has_fitness:
        kinds.append("activity")
    response.kinds = kinds
