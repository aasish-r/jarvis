"""Health goals on the Health page (#555 T4, AC20-AC23).

An active goal with a ``measure`` links to the card that shows that measure. It
decorates the card (the chart's target line, progress, pace and the goal's
Habits with this week's counts), ranks it first after pinned cards, and, when it
falls behind the pace its target needs, lists itself in Needs attention. A goal
whose measure has no data yet still yields its card, with a line saying what to
log. The goal's current value is the one the goals service derives
(``goals/measures.py``), so Goals and Health show the same number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local, user_tz, week_span
from app.domains.goals.aggregation import list_goal_commitments
from app.domains.goals.measures import MEASURE_UNITS, read_measures, weight_baseline
from app.domains.goals.models import Goal
from app.health_page.contract import (
    AttentionRow,
    CardChart,
    CardGoal,
    ChartForm,
    GoalHabit,
    HealthCard,
    PageScope,
)

#: measure -> (card key, card kind, card title, chart form, range label)
MEASURE_CARDS: dict[str, tuple[str, str, str, ChartForm, str]] = {
    "weight": ("weight", "weight", "Weight", "line", "30 days"),
    "sleep": ("sleep", "sleep", "Sleep", "bars", "14 nights"),
    "steps": ("activity", "activity", "Steps & workouts", "heatmap", "12 weeks"),
    "workouts": ("activity", "activity", "Steps & workouts", "heatmap", "12 weeks"),
    "kcal": ("food", "food", "Food", "bars", "14 days"),
}

#: What to tell Jarvis when the goal's measure has no data yet (AC23).
FIRST_LOG = {
    "weight": "Log a weigh-in",
    "sleep": "Tell Jarvis how you slept",
    "steps": "Connect Health Connect or tell Jarvis about a walk",
    "workouts": "Log a workout",
    "kcal": "Tell Jarvis what you ate",
}

#: Measures whose target is drawn on the card's chart (same unit as its points).
CHART_TARGET_MEASURES = frozenset({"weight", "sleep", "kcal"})

#: Slack before a goal reads as behind: half a kilo, a quarter hour of sleep.
WEIGHT_SLACK_KG = 0.5
SLEEP_SLACK_H = 0.25


@dataclass
class GoalLink:
    """One health goal and the card it leads."""

    goal: Goal
    card_key: str
    decoration: CardGoal
    has_data: bool

    @property
    def behind(self) -> bool:
        return self.decoration.pace == "behind"


def _num(value: float) -> str:
    if abs(value - round(value)) < 0.05:
        return f"{round(value):,}"
    return f"{value:,.1f}"


def target_text(goal: Goal) -> str:
    if goal.target_value is None:
        return "your goal"
    return f"{_num(goal.target_value)} {MEASURE_UNITS[goal.measure]}"


def _elapsed_share(start: date, deadline: date, today: date) -> float:
    span = (deadline - start).days
    if span <= 0:
        return 1.0
    return min(1.0, max(0.0, (today - start).days / span))


async def _weight_progress(
    db: AsyncSession, goal: Goal, current: float, today: date
) -> tuple[str | None, str | None]:
    target = goal.target_value
    if target is None:
        return None, None
    # The goal's start day is the owner's local day it was set, not the UTC one.
    start_day = (
        to_local(goal.created_at, await user_tz(db, goal.user_id)).date()
        if goal.created_at
        else today
    )
    baseline = await weight_baseline(db, goal.user_id, start_day)
    start_kg = baseline.kg if baseline else current
    losing = target <= start_kg
    total = abs(start_kg - target)
    done = (start_kg - current) if losing else (current - start_kg)
    verb = "lost" if losing else "gained"
    progress = f"{_num(max(done, 0.0))} of {_num(total)} kg {verb}"
    if goal.deadline is None or total == 0:
        return progress, None
    begun = max(start_day, baseline.on) if baseline else start_day
    needed = total * _elapsed_share(begun, goal.deadline, today)
    return progress, ("behind" if done + WEIGHT_SLACK_KG < needed else "on")


def _weekly_progress(goal: Goal, current: float, today: date) -> tuple[str, str | None]:
    unit = "steps" if goal.measure == "steps" else "workouts"
    target = goal.target_value
    if target is None:
        return f"{_num(current)} {unit} this week", None
    progress = f"{_num(current)} of {_num(target)} {unit} this week"
    # Days already behind us this week set the pace; today is still open.
    needed = target * (today.weekday() / 7)
    return progress, ("behind" if current + 1e-9 < int(needed) else "on")


def _sleep_progress(goal: Goal, current: float) -> tuple[str, str | None]:
    if goal.target_value is None:
        return f"{_num(current)} h a night", None
    progress = f"{_num(current)} h a night vs {_num(goal.target_value)} h"
    return progress, ("behind" if current + SLEEP_SLACK_H < goal.target_value else "on")


def _kcal_progress(goal: Goal, current: float) -> tuple[str, None]:
    if goal.target_value is None:
        return f"{_num(current)} kcal a day", None
    # Whether a kcal goal is a ceiling or a floor isn't stored, so no pace.
    return f"{_num(current)} kcal a day vs {_num(goal.target_value)}", None


async def _progress(
    db: AsyncSession, goal: Goal, current: float, today: date
) -> tuple[str | None, str | None]:
    if goal.measure == "weight":
        return await _weight_progress(db, goal, current, today)
    if goal.measure in ("steps", "workouts"):
        return _weekly_progress(goal, current, today)
    if goal.measure == "sleep":
        return _sleep_progress(goal, current)
    if goal.measure == "kcal":
        return _kcal_progress(goal, current)
    return None, None


def _lead(goals: list[Goal]) -> dict[str, Goal]:
    """One goal per card: the soonest deadline wins, then the oldest goal."""
    chosen: dict[str, Goal] = {}
    ordered = sorted(
        goals,
        key=lambda g: (g.deadline is None, g.deadline or date.max, g.created_at or datetime.min),
    )
    for goal in ordered:
        key = MEASURE_CARDS[goal.measure][0]
        chosen.setdefault(key, goal)
    return chosen


async def health_goal_links(db: AsyncSession, scope: PageScope) -> list[GoalLink]:
    """The owner's active health goals, one per card. Shared viewers get none.

    The current value comes from the same ``read_measures`` the goals service
    derives ``current_value`` with, so the two can't disagree.
    """
    if not scope.is_owner:
        return []
    rows = await db.execute(
        select(Goal).where(
            Goal.user_id == scope.owner_id,
            Goal.status == "active",
            Goal.deleted_at.is_(None),
            Goal.measure.in_(tuple(MEASURE_CARDS)),
        )
    )
    goals = list(rows.scalars().all())
    if not goals:
        return []
    lead = _lead(goals)
    readings = await read_measures(
        db, scope.owner_id, [goal.measure for goal in lead.values()], scope.today
    )
    week_start, week_end = week_span(scope.today)
    habits: dict[str, list[GoalHabit]] = {}
    for entry in await list_goal_commitments(
        db,
        scope.owner_id,
        [goal.id for goal in lead.values()],
        week_start=week_start,
        week_end=week_end,
        today=scope.today,
    ):
        idle = not entry["planned_this_week"] and not entry["done_this_week"]
        if entry.get("stopped_at") and idle:
            continue
        habits.setdefault(entry["goal_id"], []).append(
            GoalHabit(
                title=entry["title"],
                done=entry["done_this_week"],
                planned=entry["planned_this_week"],
            )
        )

    links: list[GoalLink] = []
    for card_key, goal in lead.items():
        current = readings[goal.measure].value
        data = current is not None
        progress, pace = await _progress(db, goal, current, scope.today) if data else (None, None)
        links.append(
            GoalLink(
                goal=goal,
                card_key=card_key,
                has_data=data,
                decoration=CardGoal(
                    id=goal.id,
                    name=goal.name,
                    progress=progress,
                    pace=pace,
                    habits=habits.get(goal.id, []),
                ),
            )
        )
    return links


def empty_goal_line(goal: Goal) -> str:
    return f"{FIRST_LOG[goal.measure]} to start tracking toward {target_text(goal)}"


def decorate_cards(cards: list[HealthCard], links: list[GoalLink]) -> list[HealthCard]:
    """Attach each goal to its card, adding the card when its data doesn't exist yet."""
    by_key = {card.key: card for card in cards}
    out = list(cards)
    for link in links:
        goal = link.goal
        card = by_key.get(link.card_key)
        if card is None:
            key, kind, title, form, range_label = MEASURE_CARDS[goal.measure]
            card = HealthCard(
                key=key,
                kind=kind,
                title=title,
                chart=CardChart(form=form, range_label=range_label, points=[]),
            )
            out.append(card)
            by_key[key] = card
        card.goal = link.decoration
        if not link.has_data:
            card.empty_line = empty_goal_line(goal)
        if (
            goal.measure in CHART_TARGET_MEASURES
            and goal.target_value is not None
            and card.chart is not None
        ):
            card.chart.target = goal.target_value
        if link.behind:
            card.needs_attention = True
    return out


def behind_rows(links: list[GoalLink]) -> list[AttentionRow]:
    """AC22: one Needs-attention row per goal behind the pace its target needs."""
    return [
        AttentionRow(text=f"{link.goal.name}: behind pace", card_key=link.card_key)
        for link in links
        if link.behind
    ]
