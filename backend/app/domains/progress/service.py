from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, to_local, user_tz, week_span
from app.core.time import today as today_helper
from app.domains.goals.aggregation import list_goal_commitments
from app.domains.goals.models import Goal, GoalProgress
from app.domains.progress.schemas import (
    GoalHistoryDay,
    GoalHistoryDoneItem,
    GoalHistoryNote,
    GoalHistoryResponse,
)
from app.domains.tasks.models import Task


class GoalNotFoundError(Exception):
    """The goal does not exist or is not the owner's."""


class InvalidWindowError(ValueError):
    """The requested history window is reversed or longer than ``MAX_WINDOW_DAYS``."""


#: The longest history window one request may ask for: a little over two months.
MAX_WINDOW_DAYS = 62


async def _load_user_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id).order_by(Goal.created_at.asc(), Goal.id.asc())
    )
    return list(result.scalars().all())


def _roll_up(goals: list[Goal], goal: Goal) -> list[Goal]:
    """The goal plus all of its descendants, any status."""
    children: dict[str, list[Goal]] = defaultdict(list)
    for candidate in goals:
        if candidate.parent_goal_id is not None:
            children[candidate.parent_goal_id].append(candidate)
    rolled = [goal]
    seen = {goal.id}
    queue = [goal]
    while queue:
        for child in children.get(queue.pop(0).id, []):
            if child.id not in seen:
                seen.add(child.id)
                rolled.append(child)
                queue.append(child)
    return rolled


def _pick_goal(goals: list[Goal], goal_id: str | None) -> Goal | None:
    """An explicit id is any goal the owner has. Otherwise the same default the Goals
    page opens on: the first active top-level goal, else the first top-level goal
    (a goal whose parent is not the owner's counts as top-level)."""
    if goal_id is not None:
        return next((goal for goal in goals if goal.id == goal_id), None)
    ids = {goal.id for goal in goals}
    roots = [
        goal for goal in goals if goal.parent_goal_id is None or goal.parent_goal_id not in ids
    ]
    return next((goal for goal in roots if goal.status == "active"), roots[0] if roots else None)


async def resolve_selected_goal(
    db: AsyncSession, user_id: str, *, goal_id: str | None
) -> Goal | None:
    return _pick_goal(await _load_user_goals(db, user_id), goal_id)


def _month_bounds(today: date) -> tuple[date, date]:
    first = date(today.year, today.month, 1)
    nxt = date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
    return first, nxt - timedelta(days=1)


async def _done_items_by_day(
    db: AsyncSession,
    user_id: str,
    rolled: list[Goal],
    *,
    start: date,
    end: date,
    today: date,
) -> tuple[dict[date, list[GoalHistoryDoneItem]], list[dict]]:
    """Done habits and one-off tasks per local date in ``[start, end]`` (never after today).

    Also returns the raw commitments read, which the week summary uses for its
    done-of-planned habit counts.
    """
    names = {goal.id: goal.name for goal in rolled}
    goal_ids = sorted(names)
    tz = await user_tz(db, user_id)
    by_day: dict[date, list[GoalHistoryDoneItem]] = defaultdict(list)

    # Habits: the one counting contract (list_goal_commitments), never re-derived.
    commitments = await list_goal_commitments(
        db, user_id, goal_ids, week_start=start, week_end=end + timedelta(days=1), today=today
    )
    for entry in commitments:
        for state in entry["states"]:
            day = date.fromisoformat(state["date"])
            if state["state"] == "done" and start <= day <= min(end, today):
                by_day[day].append(
                    GoalHistoryDoneItem(
                        kind="habit",
                        title=entry["title"],
                        goal_id=entry["goal_id"],
                        goal_name=names.get(entry["goal_id"], ""),
                        series_id=entry["series_id"],
                    )
                )

    # One-off tasks, bucketed by the local date of completed_at, read only for the
    # window's UTC instants so a long-lived goal never loads its whole past.
    window_start, _ = await day_bounds(db, user_id, start)
    _, window_end = await day_bounds(db, user_id, end)
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.goal_id.in_(goal_ids),
            Task.series_id.is_(None),
            Task.status == "done",
            Task.completed_at.is_not(None),
            Task.completed_at >= window_start,
            Task.completed_at < window_end,
            Task.deleted_at.is_(None),
        )
        .order_by(Task.completed_at.asc(), Task.title.asc(), Task.id.asc())
    )
    for task in result.scalars().all():
        day = to_local(task.completed_at, tz).date()
        if start <= day <= min(end, today):
            by_day[day].append(
                GoalHistoryDoneItem(
                    kind="task",
                    title=task.title,
                    goal_id=task.goal_id,
                    goal_name=names.get(task.goal_id, ""),
                    task_id=task.id,
                )
            )
    return by_day, commitments


async def _notes(
    db: AsyncSession, user_id: str, rolled: list[Goal], *, start: date | None, end: date | None
) -> list[GoalHistoryNote]:
    names = {goal.id: goal.name for goal in rolled}
    query = select(GoalProgress).where(
        GoalProgress.user_id == user_id, GoalProgress.goal_id.in_(list(names))
    )
    if start is not None:
        query = query.where(GoalProgress.date >= start)
    if end is not None:
        query = query.where(GoalProgress.date <= end)
    result = await db.execute(
        query.order_by(
            GoalProgress.date.desc(), GoalProgress.created_at.desc(), GoalProgress.id.desc()
        )
    )
    return [
        GoalHistoryNote(
            id=row.id,
            goal_id=row.goal_id,
            goal_name=names[row.goal_id],
            date=row.date,
            note=row.note,
            sentiment=row.sentiment,
        )
        for row in result.scalars().all()
    ]


async def build_goal_history(
    db: AsyncSession,
    user_id: str,
    *,
    goal_id: str,
    start: date | None = None,
    end: date | None = None,
) -> GoalHistoryResponse:
    """What was done for a goal (and all its descendants) on each day of a window.

    The window defaults to the owner's current local month; a single bound takes
    the other from its own month. Notes are not windowed. Raises
    ``GoalNotFoundError`` for a goal the owner does not have and
    ``InvalidWindowError`` for a reversed window or one over ``MAX_WINDOW_DAYS``.
    """
    goals = await _load_user_goals(db, user_id)
    goal = next((g for g in goals if g.id == goal_id), None)
    if goal is None:
        raise GoalNotFoundError(goal_id)
    rolled = _roll_up(goals, goal)
    today = await today_helper(db, user_id)
    # A missing bound comes from the other bound's month, else the current month.
    if start is None and end is None:
        start, end = _month_bounds(today)
    elif end is None:
        end = _month_bounds(start)[1]
    elif start is None:
        start = _month_bounds(end)[0]
    if start > end or (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise InvalidWindowError(
            f"window {start}..{end} must run forward and span at most {MAX_WINDOW_DAYS} days"
        )
    by_day, _ = await _done_items_by_day(db, user_id, rolled, start=start, end=end, today=today)
    days = [
        GoalHistoryDay(date=day, done=by_day.get(day, []))
        for day in (start + timedelta(days=i) for i in range(max((end - start).days + 1, 0)))
    ]
    notes = await _notes(db, user_id, rolled, start=None, end=None)
    return GoalHistoryResponse(goal_id=goal.id, start=start, end=end, days=days, notes=notes)


# --- week summary (the Assistant's progress.summary) -------------------------


@dataclass(frozen=True, slots=True)
class ProgressWeekHabit:
    """One recurring, goal-linked task with its week's planned/done counts."""

    title: str
    planned: int
    done: int


@dataclass(frozen=True, slots=True)
class ProgressWeekDone:
    """One Done item (a habit or a one-off task) of the week."""

    date: date
    kind: str
    title: str
    goal_name: str


@dataclass(frozen=True, slots=True)
class ProgressWeekNote:
    """One progress note dated in the week."""

    date: date
    goal_name: str
    note: str
    sentiment: int


@dataclass(frozen=True, slots=True)
class ProgressWeekSummary:
    """The Goals page's History over one Monday-anchored local week, for one goal.

    ``quiet_week`` is the product's quiet-week line (<= 2 days with something
    done), never a streak or a score.
    """

    week_start: date
    week_end: date
    goal_id: str | None
    goal_name: str | None
    days_with_done: int
    habits_done: int
    habits_planned: int
    quiet_week: bool
    done: list[ProgressWeekDone]
    notes: list[ProgressWeekNote]
    habits: list[ProgressWeekHabit]


async def build_week_summary(
    db: AsyncSession,
    user_id: str,
    *,
    week_start: date | None = None,
    goal_id: str | None = None,
    today: date | None = None,
) -> ProgressWeekSummary:
    """One Monday-anchored week for the selected goal, mirroring the Goals page.

    ``week_start`` is any local date, snapped to its Monday. With none, the
    current week (``today``, the user-local clock) is used. No goal produces an
    honest empty summary rather than an error.
    """
    local_today = today or await today_helper(db, user_id)
    monday, _ = week_span(week_start or local_today)
    week_end = monday + timedelta(days=6)
    goals = await _load_user_goals(db, user_id)
    goal = _pick_goal(goals, goal_id)
    if goal is None:
        return ProgressWeekSummary(
            week_start=monday,
            week_end=week_end,
            goal_id=None,
            goal_name=None,
            days_with_done=0,
            habits_done=0,
            habits_planned=0,
            quiet_week=True,
            done=[],
            notes=[],
            habits=[],
        )

    rolled = _roll_up(goals, goal)
    by_day, commitments = await _done_items_by_day(
        db, user_id, rolled, start=monday, end=week_end, today=local_today
    )
    notes = await _notes(db, user_id, rolled, start=monday, end=week_end)
    habits = [
        ProgressWeekHabit(
            title=entry["title"],
            planned=entry["planned_this_week"],
            done=entry["done_this_week"],
        )
        for entry in commitments
    ]
    days_with_done = sum(1 for items in by_day.values() if items)
    return ProgressWeekSummary(
        week_start=monday,
        week_end=week_end,
        goal_id=goal.id,
        goal_name=goal.name,
        days_with_done=days_with_done,
        habits_done=sum(habit.done for habit in habits),
        habits_planned=sum(habit.planned for habit in habits),
        quiet_week=days_with_done <= 2,
        done=[
            ProgressWeekDone(date=day, kind=item.kind, title=item.title, goal_name=item.goal_name)
            for day in sorted(by_day)
            for item in by_day[day]
        ],
        notes=[
            ProgressWeekNote(
                date=note.date, goal_name=note.goal_name, note=note.note, sentiment=note.sentiment
            )
            for note in notes
        ],
        habits=habits,
    )
