"""Health prompts and tips above the composer (#555 T5).

At most three ``HealthPrompt`` for the owner (never for a shared viewer), at most
one of them a tip. Prompts come from the owner's data; a tip points at a Health
capability the owner has not used yet. Whether a capability was used is derived
from data every time (a Health Connect link, an attachment on an episode, an
active goal tracking a measure), so a tip retires on its own. A tip is never
offered on two visits in a row: ``settings.health_page["tips"]`` maps each tip
key to the day it was last shown, and ``_visit`` to the day of the last visit.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import column, func, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import now as local_now
from app.domains.goals.models import Goal
from app.domains.health.models import HealthOccurrence, HealthOccurrenceAttachment
from app.domains.settings.service import get_health_page_state, record_health_tip_shown
from app.health_page.contract import HealthCard, HealthPrompt, PageScope
from app.health_page.everyday import FOOD_DAYS, PROTEIN_G_PER_KG, PROTEIN_SHORT_SHARE

# Light table handles, not the owning domains' models: Health reads these tables'
# rows without importing fitness, nutrition or health_connect (domain import graph).
WeightLog = table(
    "weight_logs",
    column("user_id"),
    column("date"),
    column("weight_kg"),
    column("created_at"),
    column("status"),
)
NutritionLog = table(
    "nutrition_logs",
    column("user_id"),
    column("date"),
    column("meal_type"),
    column("total_protein_g"),
    column("status"),
    column("is_skipped"),
)
# Only confirmed rows count, as on the cards (pending reviews and imports don't).
_WEIGHT_CONFIRMED = WeightLog.c.status == "confirmed"
_MEAL_COUNTED = (NutritionLog.c.status == "confirmed") & NutritionLog.c.is_skipped.is_(False)
HealthConnectDailyActivity = table("health_connect_daily_activity", column("user_id"))
HealthConnectSync = table("health_connect_syncs", column("user_id"), column("connected_at"))

MAX_PROMPTS = 3
DINNER_AFTER_HOUR = 18
VISIT_KEY = "_visit"

TIP_HEALTH_CONNECT = "health_connect"
TIP_EPISODE_REPORT = "episode_report"
TIP_HEALTH_GOAL = "health_goal"

_TIP_TEXT = {
    TIP_HEALTH_CONNECT: "Connect Health Connect so steps and weight arrive on their own",
    TIP_EPISODE_REPORT: "Drop in a report or photo to keep it with an episode",
    TIP_HEALTH_GOAL: "Tell me a health goal and I'll track it from your data",
}

_REPLY_TIP_AFTER = {
    # A related logging action -> (the tip it may carry, on which record).
    "fitness.log_weight": (TIP_HEALTH_GOAL, 3),
    "health.log_episode": (TIP_EPISODE_REPORT, 1),  # #555 T10, ADR-0062
}


def _parse(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def _health_connect_used(db: AsyncSession, user_id: str) -> bool:
    connected = await db.scalar(
        select(func.count())
        .select_from(HealthConnectSync)
        .where(
            HealthConnectSync.c.user_id == user_id, HealthConnectSync.c.connected_at.is_not(None)
        )
    )
    if connected:
        return True
    rows = await db.scalar(
        select(func.count())
        .select_from(HealthConnectDailyActivity)
        .where(HealthConnectDailyActivity.c.user_id == user_id)
    )
    return bool(rows)


async def _episode_report_used(db: AsyncSession, user_id: str) -> bool:
    """True once any episode carries a report or photo."""
    found = await db.scalar(
        select(func.count())
        .select_from(HealthOccurrenceAttachment)
        .join(HealthOccurrence, HealthOccurrence.id == HealthOccurrenceAttachment.occurrence_id)
        .where(HealthOccurrence.user_id == user_id)
    )
    return bool(found)


async def _has_episodes(db: AsyncSession, user_id: str) -> bool:
    found = await db.scalar(
        select(func.count())
        .select_from(HealthOccurrence)
        .where(HealthOccurrence.user_id == user_id)
    )
    return bool(found)


async def _health_goal_used(db: AsyncSession, user_id: str) -> bool:
    found = await db.scalar(
        select(func.count())
        .select_from(Goal)
        .where(
            Goal.user_id == user_id,
            Goal.measure.is_not(None),
            Goal.status == "active",
            Goal.deleted_at.is_(None),
        )
    )
    return bool(found)


async def _unused_tips(db: AsyncSession, user_id: str) -> list[str]:
    """Tip keys whose capability the owner has not used, most useful first."""
    tips: list[str] = []
    if not await _health_connect_used(db, user_id):
        tips.append(TIP_HEALTH_CONNECT)
    if await _has_episodes(db, user_id) and not await _episode_report_used(db, user_id):
        tips.append(TIP_EPISODE_REPORT)
    if not await _health_goal_used(db, user_id):
        tips.append(TIP_HEALTH_GOAL)
    return tips


def _offerable(tip_key: str, tips_state: dict, today: date) -> bool:
    """Not shown on the previous visit (a same-day revisit keeps showing it)."""
    shown = _parse(tips_state.get(tip_key))
    last_visit = _parse(tips_state.get(VISIT_KEY))
    if shown is None or shown >= today:
        return True
    return shown != last_visit


async def reply_tip(db: AsyncSession, user_id: str, capability_name: str) -> str | None:
    """The tip a reply may append after a related logging action, or ``None``.

    Same retirement rule as the page: a capability already used offers nothing.
    The third confirmed weigh-in points at a health goal; the first episode at
    keeping a report or photo with it.
    """
    tip_key, on_count = _REPLY_TIP_AFTER.get(capability_name, (None, 0))
    if tip_key is None:
        return None
    if tip_key == TIP_EPISODE_REPORT:
        records = await db.scalar(
            select(func.count())
            .select_from(HealthOccurrence)
            .where(HealthOccurrence.user_id == user_id)
        )
    else:
        records = await db.scalar(
            select(func.count())
            .select_from(WeightLog)
            .where(WeightLog.c.user_id == user_id, _WEIGHT_CONFIRMED)
        )
    if records != on_count:
        return None
    if tip_key not in await _unused_tips(db, user_id):
        return None
    return _TIP_TEXT[tip_key]


async def _dinner_missing(db: AsyncSession, user_id: str, now: datetime) -> bool:
    if now.hour < DINNER_AFTER_HOUR:
        return False
    dinners = await db.scalar(
        select(func.count())
        .select_from(NutritionLog)
        .where(
            NutritionLog.c.user_id == user_id,
            _MEAL_COUNTED,
            NutritionLog.c.date == now.date(),
            func.lower(NutritionLog.c.meal_type) == "dinner",
        )
    )
    return not dinners


async def _protein_trails(db: AsyncSession, user_id: str, today: date) -> bool:
    weight = await db.scalar(
        select(WeightLog.c.weight_kg)
        .where(WeightLog.c.user_id == user_id, _WEIGHT_CONFIRMED)
        .order_by(WeightLog.c.date.desc(), WeightLog.c.created_at.desc())
        .limit(1)
    )
    if not weight:
        return False
    since = today - timedelta(days=FOOD_DAYS)
    per_day = (
        select(
            NutritionLog.c.date.label("day"),
            func.sum(func.coalesce(NutritionLog.c.total_protein_g, 0)).label("protein"),
        )
        .where(
            NutritionLog.c.user_id == user_id,
            _MEAL_COUNTED,
            NutritionLog.c.date >= since,
            NutritionLog.c.date < today,
        )
        .group_by(NutritionLog.c.date)
        .subquery()
    )
    row = (await db.execute(select(func.count(), func.avg(per_day.c.protein)))).one()
    days, average = row
    return days >= 3 and (average or 0) < PROTEIN_SHORT_SHARE * PROTEIN_G_PER_KG * weight


async def _data_prompts(
    db: AsyncSession, scope: PageScope, cards: list[HealthCard]
) -> list[HealthPrompt]:
    prompts: list[HealthPrompt] = []
    now = await local_now(db, scope.owner_id)
    if await _dinner_missing(db, scope.owner_id, now):
        prompts.append(HealthPrompt(text="Log dinner"))
    if await _protein_trails(db, scope.owner_id, scope.today):
        prompts.append(HealthPrompt(text="Why am I short on protein?"))
    for card in cards:
        if card.kind == "condition" and card.needs_attention:
            prompts.append(HealthPrompt(text=f"How is my {card.title.lower()} today?"))
    return prompts


async def build_prompts(
    db: AsyncSession, scope: PageScope, cards: list[HealthCard]
) -> list[HealthPrompt]:
    if not scope.is_owner:
        return []
    state = await get_health_page_state(db, scope.owner_id)
    tips_state = state.get("tips", {})
    today = scope.today

    tip: HealthPrompt | None = None
    unused = await _unused_tips(db, scope.owner_id)
    # A revisit on the same day keeps the tip that day already showed.
    unused.sort(key=lambda key: _parse(tips_state.get(key)) != today)
    for key in unused:
        if _offerable(key, tips_state, today):
            tip = HealthPrompt(text=_TIP_TEXT[key], kind="tip", tip_key=key)
            break

    room = MAX_PROMPTS - (1 if tip else 0)
    prompts = (await _data_prompts(db, scope, cards))[:room]

    if _parse(tips_state.get(VISIT_KEY)) != today:
        # Order matters: this day's tip is judged against the previous visit first.
        if tip is not None:
            await record_health_tip_shown(db, scope.owner_id, tip.tip_key, today.isoformat())
        await record_health_tip_shown(db, scope.owner_id, VISIT_KEY, today.isoformat())
    elif tip is not None and _parse(tips_state.get(tip.tip_key)) != today:
        await record_health_tip_shown(db, scope.owner_id, tip.tip_key, today.isoformat())
    return [*prompts, *([tip] if tip else [])]
