from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.time import day_bounds, to_local, user_tz, week_span
from app.core.time import today as today_helper
from app.domains.goals.aggregation import list_goal_commitments
from app.domains.goals.models import Goal, GoalProgress
from app.domains.mental.service import get_focus_dashboard
from app.domains.planner.models import TimeBlock
from app.domains.progress.schemas import (
    CommitmentDayState,
    ProgressCommitment,
    ProgressDay,
    ProgressDayQuality,
    ProgressFront,
    ProgressGoal,
    ProgressRecoveryNote,
    ProgressSummary,
    ProgressWin,
    TransformationCalendarResponse,
)
from app.domains.tasks.models import Task


def _goal_icon(goal: Goal) -> str:
    text = f"{goal.category} {goal.name}".lower()
    if any(word in text for word in ("body", "weight", "fitness", "health", "run", "lift", "move")):
        return "dumbbell"
    if any(word in text for word in ("work", "career", "job", "business", "project")):
        return "briefcase"
    if any(word in text for word in ("money", "finance", "budget", "cash")):
        return "wallet"
    if any(word in text for word in ("learn", "study", "book", "read", "course")):
        return "book"
    if any(word in text for word in ("family", "home", "relationship", "life")):
        return "flag"
    return "target"


def _short_text(text: str, limit: int = 90) -> str:
    clean = " ".join(text.split()).strip()
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


async def _load_user_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id).order_by(Goal.created_at.asc(), Goal.id.asc())
    )
    return list(result.scalars().all())


def _active_goal(goals: list[Goal], goal_id: str | None) -> Goal | None:
    """Resolve an active goal. Prefers parent goals with children, but falls back
    to any active goal so the progress page works for flat goal structures."""
    by_id = {goal.id: goal for goal in goals}
    if goal_id is not None:
        selected = by_id.get(goal_id)
        if selected is None or selected.status != "active":
            return None
        return selected

    # Auto-pick: prefer a parent with active children, then any active goal.
    for goal in goals:
        if (
            goal.parent_goal_id is None
            and goal.status == "active"
            and any(child.parent_goal_id == goal.id and child.status == "active" for child in goals)
        ):
            return goal

    for goal in goals:
        if goal.status == "active":
            return goal
    return None


async def resolve_selected_goal(
    db: AsyncSession, user_id: str, *, goal_id: str | None
) -> Goal | None:
    goals = await _load_user_goals(db, user_id)
    return _active_goal(goals, goal_id)


async def build_empty_transformation_calendar(
    start: date | None = None, end: date | None = None
) -> TransformationCalendarResponse:
    days: list[ProgressDay] = []
    if start is not None and end is not None:
        for offset in range((end - start).days + 1):
            current = start + timedelta(days=offset)
            days.append(
                ProgressDay(
                    date=current,
                    front_ids=[],
                    quality=ProgressDayQuality(
                        goal_evidence=False,
                        plan_integrity=False,
                        focus_depth=False,
                        recovery=False,
                    ),
                    caption=None,
                    wins=[],
                    challenge=None,
                )
            )
    return TransformationCalendarResponse(
        goal=None,
        fronts=[],
        summary=ProgressSummary(
            days_with_proof=0,
            multi_front_days=0,
            recovery_days=0,
            protected_focus_minutes=0,
        ),
        days=days,
        weekly_wins=[],
        recovery_notes=[],
        commitments=[],
    )


async def _load_goal_progress(
    db: AsyncSession, user_id: str, goal_ids: set[str], start: date, end: date
) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.goal_id.in_(goal_ids),
            GoalProgress.date >= start,
            GoalProgress.date <= end,
        )
        .order_by(GoalProgress.date.asc(), GoalProgress.created_at.asc())
    )
    return list(result.scalars().all())


async def _load_completed_tasks(db: AsyncSession, user_id: str, goal_ids: set[str]) -> list[Task]:
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.goal_id.in_(goal_ids),
            Task.status == "done",
            Task.completed_at.is_not(None),
        )
    )
    return list(result.scalars().all())


async def _load_slots(db: AsyncSession, user_id: str, start: date, end: date) -> list[TimeBlock]:
    start_dt, _ = await day_bounds(db, user_id, start)
    _, end_dt = await day_bounds(db, user_id, end)
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.tasks))
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= start_dt,
            TimeBlock.starts_at < end_dt,
        )
        .order_by(TimeBlock.starts_at.asc())
    )
    return list(result.scalars().unique().all())


def _goal_response(goal: Goal, tz: ZoneInfo) -> ProgressGoal:
    # Stored instants are UTC; the start of a journey is a local date (#201).
    return ProgressGoal(
        id=goal.id,
        name=goal.name,
        start_date=to_local(goal.created_at, tz).date(),
        deadline=goal.deadline,
    )


def _fronts_for_goal(goals: list[Goal], goal: Goal) -> list[ProgressFront]:
    children = [g for g in goals if g.parent_goal_id == goal.id and g.status == "active"]
    if children:
        return [ProgressFront(id=f.id, name=f.name, icon=_goal_icon(f)) for f in children]
    # Flat goal with no children — treat the goal itself as its own front.
    return [ProgressFront(id=goal.id, name=goal.name, icon=_goal_icon(goal))]


async def build_transformation_calendar(
    db: AsyncSession,
    user_id: str,
    *,
    goal: Goal,
    start: date,
    end: date,
) -> TransformationCalendarResponse:
    tz = await user_tz(db, user_id)
    goals = await _load_user_goals(db, user_id)
    fronts = _fronts_for_goal(goals, goal)
    front_ids = {front.id for front in fronts}
    relevant_goal_ids = front_ids | {goal.id}

    # One bulk commitments read for the whole window (never per day): the day
    # detail picks its state out of this block instead of fetching again.
    today = await today_helper(db, user_id)
    commitment_entries = await list_goal_commitments(
        db,
        user_id,
        sorted(relevant_goal_ids),
        week_start=start,
        week_end=end + timedelta(days=1),
        today=today,
    )
    commitments = [
        ProgressCommitment(
            series_id=entry["series_id"],
            goal_id=entry["goal_id"],
            title=entry["title"],
            cadence=entry["cadence"],
            # The commitments read is the one counting contract; the calendar
            # only places its week numbers and per-day states onto the window.
            cadence_kind=entry["cadence_kind"],
            period=entry.get("period", "week"),
            planned_this_week=entry["planned_this_week"],
            done_this_week=entry["done_this_week"],
            stopped_at=entry["stopped_at"],
            states=[CommitmentDayState(**state) for state in entry["states"]],
        )
        for entry in commitment_entries
    ]

    progress_entries = await _load_goal_progress(db, user_id, relevant_goal_ids, start, end)
    completed_tasks = await _load_completed_tasks(db, user_id, relevant_goal_ids)
    slots = await _load_slots(db, user_id, start, end)

    progress_by_day: dict[date, list[GoalProgress]] = defaultdict(list)
    for entry in progress_entries:
        progress_by_day[entry.date].append(entry)

    tasks_by_day: dict[date, list[Task]] = defaultdict(list)
    for task in completed_tasks:
        if task.completed_at is None:
            continue
        tasks_by_day[to_local(task.completed_at, tz).date()].append(task)

    slots_by_day: dict[date, list[TimeBlock]] = defaultdict(list)
    for slot in slots:
        slots_by_day[to_local(slot.starts_at, tz).date()].append(slot)

    days: list[ProgressDay] = []
    weekly_wins_by_front: dict[str, ProgressWin] = {}
    recovery_notes: list[ProgressRecoveryNote] = []
    days_with_proof = 0
    multi_front_days = 0
    recovery_days = 0
    protected_focus_minutes = 0
    last_proof_day: date | None = None

    for offset in range((end - start).days + 1):
        current = start + timedelta(days=offset)
        if current > today:
            days.append(
                ProgressDay(
                    date=current,
                    front_ids=[],
                    quality=ProgressDayQuality(
                        goal_evidence=False,
                        plan_integrity=False,
                        focus_depth=False,
                        recovery=False,
                    ),
                    caption=None,
                    wins=[],
                    challenge=None,
                )
            )
            continue

        day_progress = progress_by_day.get(current, [])
        day_tasks = tasks_by_day.get(current, [])
        day_slots = slots_by_day.get(current, [])
        focus = await get_focus_dashboard(db, user_id, current)

        front_ids_for_day: list[str] = []
        captions: list[str] = []
        wins: list[str] = []

        for entry in day_progress:
            if entry.note.strip():
                captions.append(_short_text(entry.note))
                wins.append(_short_text(entry.note, 60))
            if entry.goal_id in front_ids:
                front_ids_for_day.append(entry.goal_id)
                weekly_wins_by_front.setdefault(
                    entry.goal_id,
                    ProgressWin(
                        front_id=entry.goal_id,
                        title=_short_text(entry.note, 60),
                        body=_short_text(entry.note, 110),
                    ),
                )

        for task in day_tasks:
            wins.append(_short_text(task.title, 60))
            if task.goal_id in front_ids:
                front_ids_for_day.append(task.goal_id)
                weekly_wins_by_front.setdefault(
                    task.goal_id,
                    ProgressWin(
                        front_id=task.goal_id,
                        title=_short_text(task.title, 60),
                        body=_short_text(task.title, 110),
                    ),
                )

        slot_titles = []
        linked_completed_tasks = 0
        for slot in day_slots:
            slot_titles.append(slot.title)
            slot_goal_ids = {
                task.goal_id for task in slot.tasks if task.goal_id in relevant_goal_ids
            }
            if slot_goal_ids:
                front_ids_for_day.extend(gid for gid in slot_goal_ids if gid in front_ids)
            if any(task.completed_at is not None and task.status == "done" for task in slot.tasks):
                linked_completed_tasks += 1

        stats = focus.get("stats", {})
        planned_focus_minutes = int(stats.get("planned_focus_minutes", 0) or 0)
        actual_focus_minutes = int(stats.get("actual_focus_minutes", 0) or 0)
        slipped_minutes = int(stats.get("slipped_minutes", 0) or 0)
        top_distractions = focus.get("top_distractions", [])
        top_distraction = top_distractions[0]["label"] if top_distractions else None
        clean_focus_blocks = actual_focus_minutes > 0 and slipped_minutes <= 5
        distraction_leakage_low = actual_focus_minutes > 0 and slipped_minutes <= max(
            5, actual_focus_minutes // 4
        )

        goal_evidence = bool(
            day_progress or day_tasks or front_ids_for_day or planned_focus_minutes
        )
        plan_integrity = bool(linked_completed_tasks or clean_focus_blocks)
        focus_depth = bool(actual_focus_minutes > 0 and distraction_leakage_low)
        proof_today = goal_evidence or plan_integrity or focus_depth
        recovery = bool(
            proof_today
            and (
                (last_proof_day is not None and (current - last_proof_day).days > 1)
                or (goal_evidence and not plan_integrity)
                or slipped_minutes >= 15
            )
        )

        if proof_today:
            days_with_proof += 1
            last_proof_day = current
        if len(set(front_ids_for_day)) > 1:
            multi_front_days += 1
        if recovery:
            recovery_days += 1
            recovery_notes.append(
                ProgressRecoveryNote(
                    date=current,
                    body=(
                        captions[0]
                        if captions
                        else top_distraction or "Recovered with visible proof."
                    ),
                )
            )
        if focus_depth:
            protected_focus_minutes += actual_focus_minutes

        caption = captions[0] if captions else (top_distraction if recovery else None)
        challenge = None
        if slipped_minutes > 0:
            challenge = top_distraction or f"{slipped_minutes}m slipped"
        elif not plan_integrity and goal_evidence:
            challenge = "Plan was thin"

        days.append(
            ProgressDay(
                date=current,
                front_ids=sorted(set(front_ids_for_day)),
                quality=ProgressDayQuality(
                    goal_evidence=goal_evidence,
                    plan_integrity=plan_integrity,
                    focus_depth=focus_depth,
                    recovery=recovery,
                ),
                caption=caption,
                wins=sorted(set(wins)),
                challenge=challenge,
            )
        )

    return TransformationCalendarResponse(
        goal=_goal_response(goal, tz),
        fronts=fronts,
        summary=ProgressSummary(
            days_with_proof=days_with_proof,
            multi_front_days=multi_front_days,
            recovery_days=recovery_days,
            protected_focus_minutes=protected_focus_minutes,
        ),
        days=days,
        weekly_wins=list(weekly_wins_by_front.values()),
        recovery_notes=recovery_notes,
        commitments=commitments,
    )


# --- week summary (T3/#302) -------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProgressWeekHabit:
    """One recurring, goal-linked task with its week's planned/done counts."""

    title: str
    planned: int
    done: int


@dataclass(frozen=True, slots=True)
class ProgressWeekSummary:
    """The Progress reads over one Monday-anchored local week.

    A read-only aggregation for the Assistant's ``progress.summary`` (T3/#302):
    it reuses the transformation calendar (goal evidence, wins, recovery, focus
    minutes, habits) instead of re-deriving any of it, and adds only the
    week-level rollup. ``quiet_week`` uses the calendar's own ``days_with_proof``
    (≤2 proof days), the product's quiet-week line, never a streak or a score.
    """

    week_start: date
    week_end: date
    goal_id: str | None
    goal_name: str | None
    days_with_proof: int
    multi_front_days: int
    recovery_days: int
    protected_focus_minutes: int
    done_items: int
    planned_items: int
    quiet_week: bool
    wins: list[str]
    habits: list[ProgressWeekHabit]


async def build_week_summary(
    db: AsyncSession,
    user_id: str,
    *,
    week_start: date | None = None,
    goal_id: str | None = None,
    today: date | None = None,
) -> ProgressWeekSummary:
    """The Progress week read: one Monday-anchored week for the selected goal.

    ``week_start`` is any local date; it is snapped to that week's Monday with
    ``core.time.week_span`` so a mid-week date resolves to the same week. With
    none supplied, the current week (``today``, the user-local clock) is used.
    No active goal produces an honest empty summary rather than an error.
    """
    anchor = week_start or today or await today_helper(db, user_id)
    monday, _ = week_span(anchor)
    week_end = monday + timedelta(days=6)
    goal = await resolve_selected_goal(db, user_id, goal_id=goal_id)
    if goal is None:
        return ProgressWeekSummary(
            week_start=monday,
            week_end=week_end,
            goal_id=None,
            goal_name=None,
            days_with_proof=0,
            multi_front_days=0,
            recovery_days=0,
            protected_focus_minutes=0,
            done_items=0,
            planned_items=0,
            quiet_week=True,
            wins=[],
            habits=[],
        )

    calendar = await build_transformation_calendar(
        db, user_id, goal=goal, start=monday, end=week_end
    )
    habits = [
        ProgressWeekHabit(
            title=commitment.title,
            planned=commitment.planned_this_week,
            done=commitment.done_this_week,
        )
        for commitment in calendar.commitments
    ]
    wins = list(dict.fromkeys(win for day in calendar.days for win in day.wins))
    return ProgressWeekSummary(
        week_start=monday,
        week_end=week_end,
        goal_id=goal.id,
        goal_name=goal.name,
        days_with_proof=calendar.summary.days_with_proof,
        multi_front_days=calendar.summary.multi_front_days,
        recovery_days=calendar.summary.recovery_days,
        protected_focus_minutes=calendar.summary.protected_focus_minutes,
        done_items=sum(habit.done for habit in habits),
        planned_items=sum(habit.planned for habit in habits),
        quiet_week=calendar.summary.days_with_proof <= 2,
        wins=wins,
        habits=habits,
    )
