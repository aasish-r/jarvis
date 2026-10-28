"""Goal-level aggregations.

The per-goal task counts served by the ``open_goals`` and ``momentum`` widgets
used to live in ``app/widgets/``. They are goal concerns, so the owning domain
computes them and the widgets only shape the response.

Effort counts a row once, whichever way it qualifies: a confirmed one-off task
created inside the window, or a completed recurring occurrence whose
``completed_at`` is inside it. The two branches are OR'd over the same row, so a
row can never double-count. Open and Missed occurrences match neither branch, so
a goal-linked habit shows exactly the days the user completed.
"""

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.recurrence import RecurrenceRule, cadence_label, next_occurrence
from app.core.time import day_bounds, to_local, to_naive_utc, today, user_tz, week_span
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.quota import (
    CADENCE_DATE_SET,
    CADENCE_QUOTA,
    MIN_TARGET,
    PERIOD_WEEK,
    is_quota_series,
    log_count,
    quota_label,
    quota_period_span,
    target_snapshot,
)
from app.domains.tasks.recurrence import repeat_payload

logger = logging.getLogger(__name__)


def _effort_conditions(
    user_id: str,
    goal_id: str,
    *,
    start_utc: datetime,
    end_utc: datetime | None = None,
) -> list:
    """The one effort predicate: one-off-created OR occurrence-completed.

    Both branches are scoped to one task row and OR'd, so each row counts once.
    The recurring branch is deliberately limited to rows with a series link and
    ``status == "done"`` — an open occurrence or a system-skipped (Missed) one
    never inflates effort.
    """
    one_off = and_(
        Task.status == "confirmed",
        Task.created_at >= to_naive_utc(start_utc),
    )
    occurrence = and_(
        Task.series_id.is_not(None),
        Task.status == "done",
        Task.completed_at.is_not(None),
        Task.completed_at >= to_naive_utc(start_utc),
    )
    if end_utc is not None:
        one_off = and_(one_off, Task.created_at < to_naive_utc(end_utc))
        occurrence = and_(occurrence, Task.completed_at < to_naive_utc(end_utc))
    return [Task.user_id == user_id, Task.goal_id == goal_id, or_(one_off, occurrence)]


async def _count_effort(
    db: AsyncSession,
    user_id: str,
    goal_id: str,
    *,
    start_utc: datetime,
    end_utc: datetime | None = None,
) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(Task)
        .where(*_effort_conditions(user_id, goal_id, start_utc=start_utc, end_utc=end_utc))
    )
    return result.scalar() or 0


async def list_open_goals(db: AsyncSession, user_id: str) -> list[dict]:
    """Active goals with the count of confirmed tasks created in the last 7 days."""
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today_d = await today(db, user_id)
    week_ago = today_d - timedelta(days=7)
    # Stored timestamps are naive UTC; compare instants, never a date string
    # against a datetime column (#201).
    week_start_utc, _ = await day_bounds(db, user_id, week_ago)
    goal_data = []
    for goal in goals:
        count = await _count_effort(db, user_id, goal.id, start_utc=week_start_utc)
        goal_data.append(
            {
                "id": goal.id,
                "name": goal.name,
                "effort_this_week": count,
            }
        )
    return goal_data


async def list_momentum(db: AsyncSession, user_id: str) -> list[dict]:
    """Active goals with the confirmed-task count for each of the last 4 weeks."""
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today_d = await today(db, user_id)
    goal_data = []
    for goal in goals:
        weeks = []
        for w in range(4):
            week_start = today_d - timedelta(days=today_d.weekday() + 7 * w)
            week_end = week_start + timedelta(days=6)
            start_utc, _ = await day_bounds(db, user_id, week_start)
            _, end_utc = await day_bounds(db, user_id, week_end)
            count = await _count_effort(db, user_id, goal.id, start_utc=start_utc, end_utc=end_utc)
            weeks.append(count)
        goal_data.append({"id": goal.id, "name": goal.name, "weeks": list(reversed(weeks))})
    return goal_data


def _series_rule(series: TaskSeries) -> RecurrenceRule:
    """Project the stored anchor columns onto the shared pure recurrence rule."""
    return RecurrenceRule(
        freq=series.freq,
        interval=series.interval,
        dow_mask=series.dow_mask,
        month_day=series.month_day,
        until=series.until,
        count=series.count,
        start_date=series.start_date,
    )


def _expected_days(series: TaskSeries, *, week_start: date, week_end: date) -> set[date]:
    """Rule dates inside the week, derived without writing any future row.

    Iterating ``next_occurrence`` keeps this proportional to the week, not to the
    series' age (a daily series started years ago still costs seven steps).
    """
    rule = _series_rule(series)
    expected: set[date] = set()
    cursor = next_occurrence(rule, max(week_start, series.start_date))
    while cursor is not None and cursor < week_end:
        expected.add(cursor)
        cursor = next_occurrence(rule, cursor + timedelta(days=1))
    return expected


def _occurrence_state(row: Task, *, day: date, today_local: date) -> str:
    """One planned day's state, from the occurrence row that records it."""
    if row.status == "done":
        return "done"
    if row.status == "skipped":
        # A user skip and a system close must stay distinguishable (ADR-0038).
        return "missed" if row.auto_skipped_at is not None else "skipped"
    # Unresolved: today and the two-day grace read as "still open"; a row dated
    # later than today can only exist transiently, and reads as planned.
    return "open" if day <= today_local else "planned"


def _quota_commitment(
    series: TaskSeries,
    *,
    rows: dict[date, Task],
    week: list[date],
    today: date,
    stopped_at: str | None,
) -> dict:
    """A quota row: the target is the plan, completions are the done count.

    The denominator is the target in force when its period was kept — the first
    completion's ``quota_target`` snapshot, else the current ``target_count`` (a
    period with no completion has nothing to snapshot). Days carry only
    ``done``/``not_planned``: a quota names no day, so it can never be planned,
    open, skipped or missed. ``left`` never goes negative, and an over-target
    period simply reports ``done > planned`` (the surfaces word that honestly).

    The period is the quota's own (local week or calendar month). The numeric
    fields keep their shipped ``_this_week`` names for wire compatibility, but
    they count the quota's period; the additive ``period`` says which unit the
    surfaces should word. A doubled log day is counted by ``quota_count``.
    """
    period = series.period or PERIOD_WEEK
    period_start, period_end = quota_period_span(today, period)
    period_rows = [
        row
        for day, row in rows.items()
        if period_start <= day < period_end and row.status == "done"
    ]
    target = target_snapshot(period_rows, series.target_count or MIN_TARGET)
    done = sum(log_count(row) for row in period_rows)
    states: list[dict] = []
    for day in week:
        row = rows.get(day)
        states.append(
            {
                "date": day.isoformat(),
                "state": "done" if row is not None and row.status == "done" else "not_planned",
            }
        )
    return {
        "series_id": series.id,
        "goal_id": series.goal_id,
        "title": series.title,
        "cadence": quota_label(target, period),
        "cadence_kind": CADENCE_QUOTA,
        "period": period,
        # The rule itself, so the Goals habit row can open the one repeat editor
        # even on a day with no occurrence row (it edits the series directly).
        "repeat": repeat_payload(series),
        "since": series.start_date.isoformat(),
        "stopped_at": stopped_at,
        "planned_this_week": target,
        "done_this_week": done,
        "left_this_week": max(0, target - done),
        "states": states,
    }


async def count_live_commitments(db: AsyncSession, user_id: str, goal_id: str) -> int:
    """Repeating tasks still running under one goal (a commitment count)."""
    result = await db.execute(
        select(func.count())
        .select_from(TaskSeries)
        .where(
            TaskSeries.user_id == user_id,
            TaskSeries.goal_id == goal_id,
            TaskSeries.ended_at.is_(None),
        )
    )
    return result.scalar() or 0


async def detach_goal_tasks(db: AsyncSession, user_id: str, goal_id: str) -> int:
    """Drop the goal link from its repeating tasks and occurrences.

    A goal delete is a hard delete and SQLite does not enforce the anchor's
    ``ON DELETE SET NULL`` (``PRAGMA foreign_keys`` is off), so the detach has to
    be explicit: the tasks keep repeating as ordinary tasks instead of holding a
    dangling goal id that no surface can resolve. Returns the series count.
    """
    series = await db.execute(
        select(func.count())
        .select_from(TaskSeries)
        .where(TaskSeries.user_id == user_id, TaskSeries.goal_id == goal_id)
    )
    series_count = series.scalar() or 0
    await db.execute(
        update(TaskSeries)
        .where(TaskSeries.user_id == user_id, TaskSeries.goal_id == goal_id)
        .values(goal_id=None)
    )
    await db.execute(
        update(Task).where(Task.user_id == user_id, Task.goal_id == goal_id).values(goal_id=None)
    )
    return series_count


async def list_goal_commitments(
    db: AsyncSession,
    user_id: str,
    goal_ids: Sequence[str],
    *,
    week_start: date,
    week_end: date,
    today: date,
) -> list[dict]:
    """Adherence for the goal-linked recurring tasks (commitments) in one week.

    This is a **derived read**: a commitment is an ordinary repeating task whose
    ``goal_id`` is set, so there is no commitment table and no completion log of
    its own. The contract, in order:

    * the week is user-local and Monday-anchored; callers pass ``week_start``,
      ``week_end`` (exclusive) and the local ``today`` (never a server date);
    * the **past** is read from occurrence rows, bucketed by ``scheduled_date`` —
      a late tick inside the two-day grace still belongs to its planned day;
    * the **future** is derived from the anchor rule; no future row is created;
    * a soft-deleted occurrence is not part of the plan (the user removed it and
      it can never be re-created);
    * ``planned_this_week`` is the week's whole plan; ``left_this_week`` is only
      what is still actionable (today and later), so a past Missed day never
      reads as "1 left";
    * a stopped series keeps its history and gets no future expectation;
    * a **quota** series (``cadence="quota"``, "N times a week, any day") names no
      day: its plan is its target (the first completion's ``quota_target``
      snapshot, else the current ``target_count``), its done count is the done
      completions in the local week, and ``left`` is never negative. Its days are
      only ``done`` (a completion) or ``not_planned`` (an unlogged day) — a quota
      never reads as planned/open/missed/skipped.

    Two queries in total (series, then their occurrences for the window), so the
    Goals page can batch one call per page instead of one per goal.
    """
    goal_ids = [goal_id for goal_id in goal_ids if goal_id]
    if not goal_ids:
        return []

    tz = await user_tz(db, user_id)
    series_result = await db.execute(
        select(TaskSeries)
        .where(TaskSeries.user_id == user_id, TaskSeries.goal_id.in_(goal_ids))
        .order_by(TaskSeries.created_at.asc(), TaskSeries.id.asc())
    )
    series_list = list(series_result.scalars().all())
    if not series_list:
        return []

    # A quota counts its own current period (week or month) while the requested
    # window (a month, for the Progress day detail) only supplies the per-day
    # states. Read the union so a month read still counts the current week and a
    # monthly quota still sees its whole month; a week read stays a week.
    today_week_start, today_week_end = week_span(today)
    today_month_start = date(today.year, today.month, 1)
    today_month_end = (
        date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
    )
    query_start = min(week_start, today_week_start, today_month_start)
    query_end = max(week_end, today_week_end, today_month_end)

    # Soft-deleted occurrences are read too: a day the user removed must not
    # fall back to the rule and be re-invented as planned (the unique index
    # keeps that date from being re-created, so it is gone for good).
    occurrence_result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.series_id.in_([series.id for series in series_list]),
            Task.scheduled_date.is_not(None),
            Task.scheduled_date >= query_start,
            Task.scheduled_date < query_end,
        )
    )
    rows_by_series: dict[str, dict[date, Task]] = defaultdict(dict)
    removed_by_series: dict[str, set[date]] = defaultdict(set)
    for row in occurrence_result.scalars().all():
        if row.deleted_at is not None:
            removed_by_series[row.series_id].add(row.scheduled_date)
        else:
            rows_by_series[row.series_id][row.scheduled_date] = row

    week = [week_start + timedelta(days=offset) for offset in range((week_end - week_start).days)]
    commitments: list[dict] = []
    for series in series_list:
        ended_local = to_local(series.ended_at, tz).date() if series.ended_at is not None else None
        rows = rows_by_series.get(series.id, {})
        stopped_at = ended_local.isoformat() if ended_local is not None else None

        if is_quota_series(series):
            commitments.append(
                _quota_commitment(
                    series,
                    rows=rows,
                    week=week,
                    today=today,
                    stopped_at=stopped_at,
                )
            )
            continue

        expected = _expected_days(series, week_start=week_start, week_end=week_end)

        states: list[dict] = []
        planned = 0
        done = 0
        for day in week:
            row = rows.get(day)
            if row is not None:
                state = _occurrence_state(row, day=day, today_local=today)
                planned += 1
                if state == "done":
                    done += 1
            else:
                in_rule = (
                    day not in removed_by_series.get(series.id, set())
                    and day in expected
                    and day >= series.start_date
                    and (ended_local is None or day <= ended_local)
                )
                # A day the rule asks for but has not arrived is planned; an
                # elapsed day with no row is simply not part of the plan.
                state = "planned" if in_rule and day >= today else "not_planned"
                if state == "planned":
                    planned += 1
            states.append({"date": day.isoformat(), "state": state})

        left = sum(
            1
            for entry in states
            if entry["state"] in ("open", "planned") and date.fromisoformat(entry["date"]) >= today
        )
        commitments.append(
            {
                "series_id": series.id,
                "goal_id": series.goal_id,
                "title": series.title,
                "cadence": cadence_label(_series_rule(series)),
                "cadence_kind": CADENCE_DATE_SET,
                "period": PERIOD_WEEK,
                "repeat": repeat_payload(series),
                "since": series.start_date.isoformat(),
                "stopped_at": stopped_at,
                "planned_this_week": planned,
                "done_this_week": done,
                "left_this_week": left,
                "states": states,
            }
        )
    return commitments
