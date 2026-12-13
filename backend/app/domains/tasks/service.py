import logging
from collections.abc import Collection
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import false as sa_false
from sqlalchemy import func as sa_func
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.purge import delete_with_dependents
from app.core.time import day_bounds, user_tz
from app.core.time import today as today_helper
from app.domains.comments.models import TaskComment
from app.domains.goals.models import Goal
from app.domains.notifications.service import cancel_by_ref, schedule
from app.domains.tasks.events_service import log_event
from app.domains.tasks.models import CLOSED_STATUSES, Task, TaskSeries
from app.domains.tasks.quota import (
    CADENCE_DATE_SET,
    CADENCE_QUOTA,
    PERIOD_WEEK,
    is_quota_series,
)
from app.domains.tasks.recurrence import (
    OCCURRENCE_TEMPLATE_FIELDS,
    SERIES_RULE_FIELDS,
    anchored_rule_from_repeat,
    parse_repeat,
    quota_fields_from_repeat,
)
from app.domains.tasks.schemas import TaskFilter

logger = logging.getLogger(__name__)

RANK_STRIDE = 1024
RANK_REBALANCE_THRESHOLD = 1

TASK_REMINDER_KINDS = ("task_reminder", "task_due")
DUE_REMINDER_HOUR = 9
_TASK_REMINDER_INACTIVE_STATUSES = frozenset({"done", "skipped", "pending_review"})
_TASK_REMINDER_BODIES = {
    "task_reminder": "Your scheduled task starts now.",
    "task_due": "This task is due today.",
}
#: Month/weekday abbreviations for the day label a recurring occurrence names in
#: its reminder title. Fixed English, independent of the process locale.
_WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTH_LABELS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


class DuplicateQuotaLogError(ValueError):
    """A concurrent quota log lost the race for the same local day.

    A repeated log is no longer a conflict — it increments the day's count
    (#310) — so this now covers only the narrow insert race the unique index
    rejects. Callers still map it to a clear 409.
    """


#: Statuses a task can still carry while unscheduled and owed by a day.
PLANNABLE_STATUSES = ("pending_review", "confirmed")
#: Statuses that close an occurrence's day: the row is evidence, not editable plan.
OCCURRENCE_RESOLVED_STATUSES = CLOSED_STATUSES


def is_open_occurrence(task: Task) -> bool:
    """True when ``task`` is a rule-created occurrence whose day is still open.

    Only an open occurrence's repeat rule / template fields may change the
    series; a resolved row (done, skipped or Missed) edits its own history only.
    """
    return task.series_id is not None and task.status not in OCCURRENCE_RESOLVED_STATUSES


#: Canonical order of the plannable day read: priority, then soonest due (undated
#: last), then the board's within-band rank as a deterministic tie-break.
PLANNABLE_ORDER = (Task.priority.asc(), Task.due_date.asc().nulls_last(), Task.sort_rank.asc())


async def assign_initial_rank(db: AsyncSession, user_id: str, priority: int) -> int:
    """Return rank for a new task at the bottom of its priority band."""
    result = await db.execute(
        select(sa_func.max(Task.sort_rank)).where(
            Task.user_id == user_id, Task.priority == priority
        )
    )
    current_max = result.scalar_one_or_none()
    return (current_max or 0) + RANK_STRIDE


async def _rebalance_band(db: AsyncSession, user_id: str, priority: int) -> None:
    """Re-number every task in (user_id, priority) by RANK_STRIDE in current order."""
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.priority == priority)
        .order_by(Task.sort_rank, Task.id)
    )
    for i, task in enumerate(result.scalars().all(), start=1):
        task.sort_rank = i * RANK_STRIDE
    await db.flush()


async def _get_goal_owned_by_user(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id, Goal.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def _resolve_task_life_area(
    db: AsyncSession, user_id: str, data: dict, existing_goal_id: str | None = None
) -> str:
    if "life_area" in data and data["life_area"] is not None:
        return data["life_area"]

    goal_id = data.get("goal_id", existing_goal_id)
    if goal_id is None:
        return "personal"

    goal = await _get_goal_owned_by_user(db, user_id, goal_id)
    if goal is None:
        raise ValueError("goal not found")
    return goal.life_area


def _with_comment_counts(query):
    subq = (
        select(TaskComment.task_id, sa_func.count(TaskComment.id).label("cnt"))
        .group_by(TaskComment.task_id)
        .subquery()
    )
    return query.add_columns(sa_func.coalesce(subq.c.cnt, 0).label("comment_count")).outerjoin(
        subq, subq.c.task_id == Task.id
    )


def _hydrate_rows(rows) -> list[Task]:
    out: list[Task] = []
    for task, cnt in rows:
        task.comment_count = int(cnt)
        out.append(task)
    return out


def _apply_task_filter(query, filters: TaskFilter | None):
    """Narrow a task query by the shared Task Filter.

    This is the one place filter fields are turned into SQL, so a field added
    to ``TaskFilter`` is honoured by every task read at once.
    """
    if filters is None:
        return query
    if filters.status == "open":
        query = query.where(Task.status.not_in(CLOSED_STATUSES))
    elif filters.status is not None:
        query = query.where(Task.status == filters.status)
    if filters.priority is not None:
        query = query.where(Task.priority == filters.priority)
    if filters.life_area is not None:
        query = query.where(Task.life_area == filters.life_area)
    if filters.goal_id is not None:
        # Equality is enough: tasks are already user-scoped, so an id the user
        # does not own simply matches nothing rather than raising.
        query = query.where(Task.goal_id == filters.goal_id)
    if filters.due_after is not None:
        query = query.where(Task.due_date.is_not(None), Task.due_date >= filters.due_after)
    if filters.due_before is not None:
        query = query.where(Task.due_date.is_not(None), Task.due_date < filters.due_before)
    if filters.created_after is not None:
        query = query.where(Task.created_at >= filters.created_after)
    if filters.created_before is not None:
        query = query.where(Task.created_at < filters.created_before)
    if filters.scheduled_after is not None:
        query = query.where(
            Task.scheduled_date.is_not(None), Task.scheduled_date >= filters.scheduled_after
        )
    if filters.scheduled_before is not None:
        query = query.where(
            Task.scheduled_date.is_not(None), Task.scheduled_date < filters.scheduled_before
        )
    if filters.unscheduled:
        query = query.where(Task.scheduled_date.is_(None))
    if filters.recurring is True:
        query = query.where(Task.series_id.is_not(None))
    elif filters.recurring is False:
        query = query.where(Task.series_id.is_(None))
    if filters.query:
        query = query.where(
            or_(
                Task.title.icontains(filters.query, autoescape=True),
                Task.description.icontains(filters.query, autoescape=True),
            )
        )
    if filters.ids is not None:
        # An explicit selection: an empty list is a real "match nothing" value,
        # not an absent predicate, so composed filters cannot widen it.
        query = query.where(Task.id.in_(filters.ids)) if filters.ids else query.where(sa_false())
    return query


# The narrowing predicates a view count leaves out. `status` is not here: it
# scopes the view itself (the list read is always ``status=open`` from the UI),
# so X-Total-Count honours it and clears only the narrowing fields. Derived from
# the model so a new TaskFilter field is cleared without touching this tuple.
_VIEW_COUNT_CLEARED_FIELDS = tuple(field for field in TaskFilter.model_fields if field != "status")


def _view_count_filter(filters: TaskFilter | None) -> TaskFilter | None:
    """Return the filter used for ``X-Total-Count``.

    The count is the size of the view *before* the narrowing predicates are
    applied, so the UI can render "Showing X of Y" against the same view. The
    view scope (``status``) stays; every narrowing field is cleared. This
    generalises the #104 rule (which cleared only ``priority``) to the fields
    #105 and #106 add.
    """
    if filters is None:
        return None
    return filters.model_copy(update={field: None for field in _VIEW_COUNT_CLEARED_FIELDS})


def _coerce_task_filter(
    status: str | None, priority: int | None, filters: TaskFilter | None
) -> TaskFilter | None:
    if filters is not None:
        return filters
    if status is None and priority is None:
        return None
    return TaskFilter(status=status, priority=priority)


def _tasks_query(user_id: str):
    # Soft-deleted tasks leave every read. The exclusion lives in the base query
    # (not in ``_apply_task_filter``) so it is never cleared by a filter value.
    return select(Task).where(Task.user_id == user_id, Task.deleted_at.is_(None))


def _week_query(user_id: str, week_start: date):
    week_end = week_start + timedelta(days=7)
    return _tasks_query(user_id).where(
        Task.scheduled_date >= week_start, Task.scheduled_date < week_end
    )


def _backlog_query(user_id: str, today_d: date):
    return _tasks_query(user_id).where(
        (Task.status == "confirmed")
        | ((Task.status == "scheduled") & (Task.scheduled_date < today_d))
    )


async def _count_tasks(db: AsyncSession, query) -> int:
    result = await db.execute(select(sa_func.count()).select_from(query.subquery()))
    return int(result.scalar_one())


async def list_tasks(
    db: AsyncSession,
    user_id: str,
    status: str | None = None,
    priority: int | None = None,
    filters: TaskFilter | None = None,
) -> list[Task]:
    filters = _coerce_task_filter(status, priority, filters)
    query = _apply_task_filter(_tasks_query(user_id), filters)
    query = _with_comment_counts(query)
    result = await db.execute(query)
    tasks = _hydrate_rows(result.all())
    logger.debug("Listed tasks user=%s status=%s count=%d", user_id, status, len(tasks))
    return tasks


async def count_tasks(db: AsyncSession, user_id: str, filters: TaskFilter | None = None) -> int:
    """Count the list view before its narrowing predicates (the X of Y total)."""
    query = _apply_task_filter(_tasks_query(user_id), _view_count_filter(filters))
    return await _count_tasks(db, query)


async def list_matching_tasks(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> list[Task]:
    """Every non-deleted task matching the shared Task Filter.

    The bulk Capabilities' server-side resolver: one predicate in, the exact
    rows to act on out. Soft-deleted rows leave through ``_tasks_query`` just as
    they do for every read.
    """
    query = _apply_task_filter(_tasks_query(user_id), filters)
    result = await db.execute(query)
    return list(result.scalars().all())


async def list_bulk_tasks(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> list[Task]:
    """The rows a bulk lifecycle verb acts on: open ones unless the filter says otherwise.

    A bulk verb ("complete everything from today") must never reopen a resolved
    row: done and skipped rows are history, so they are excluded when the caller
    gives no explicit ``status``. An explicit status (``status="done"``) still
    wins, because the filter is the user's statement of which rows they mean.
    """
    query = _apply_task_filter(_tasks_query(user_id), filters)
    if filters is None or filters.status is None:
        query = query.where(Task.status.not_in(OCCURRENCE_RESOLVED_STATUSES))
    result = await db.execute(query)
    return list(result.scalars().all())


async def count_matching_tasks(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> int:
    """How many non-deleted tasks match the filter, without loading them.

    Used to build a destructive action's confirmation summary before the user
    commits, so the count is never a surprise.
    """
    query = _apply_task_filter(_tasks_query(user_id), filters)
    return await _count_tasks(db, query)


async def list_completed_tasks_in_range(
    db: AsyncSession, user_id: str, *, start: date, end: date
) -> list[Task]:
    """Tasks the user completed between the local days ``start`` and ``end`` (inclusive).

    ``completed_at`` is a UTC instant, so the local-day window is resolved through
    the user's timezone before it becomes a SQL predicate. Soft-deleted rows are
    excluded, as everywhere else. Each task carries ``goal_name`` (null when it
    belongs to no goal) for the calendar's day-detail panel.
    """
    start_utc, _ = await day_bounds(db, user_id, start)
    _, end_utc = await day_bounds(db, user_id, end)
    result = await db.execute(
        select(Task, Goal.name)
        .outerjoin(Goal, Goal.id == Task.goal_id)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status == "done",
            Task.completed_at.is_not(None),
            Task.completed_at >= start_utc,
            Task.completed_at < end_utc,
        )
        .order_by(Task.completed_at.asc())
    )
    tasks: list[Task] = []
    for task, goal_name in result.all():
        task.goal_name = goal_name
        tasks.append(task)
    return tasks


async def list_completed_tasks_on_day(db: AsyncSession, user_id: str, on: date) -> list[Task]:
    """Tasks the user completed on one local day; the day-detail read.

    A single-day read is the range read with both ends on the same local day, so
    the timezone handling and soft-delete exclusion stay in one place.
    """
    return await list_completed_tasks_in_range(db, user_id, start=on, end=on)


# --- The plannable day read --------------------------------------------------


def _plannable_day_predicate(day: date):
    """The one "this local day owes the user this task" predicate.

    Three ways a task is owed by ``day``: it is still unscheduled and awaiting
    work, or its due date has passed, or its scheduled date has passed. The two
    date comparisons are half-open (``<``), so a task due or scheduled *on*
    ``day`` belongs to that day's plan rather than to the "owed" rail.

    A skipped task is never owed: the user (or the system, for a missed
    occurrence) already closed that day, so only the two *dated* branches need
    the guard — the unscheduled branch is already limited to open statuses.

    This OR shape cannot be expressed as a ``TaskFilter``, which is why the day
    read is a named read rather than a filter field (ADR-0024 exception; see
    ``tasks/README.md``). It is the only place this predicate may be written.
    """
    not_skipped = Task.status != "skipped"
    return or_(
        (Task.scheduled_date.is_(None)) & (Task.status.in_(PLANNABLE_STATUSES)),
        not_skipped & (Task.due_date < day),
        not_skipped & (Task.scheduled_date < day),
    )


async def plannable_tasks(
    db: AsyncSession,
    user_id: str,
    day: date,
    *,
    exclude_ids: Collection[str] = (),
    filters: TaskFilter | None = None,
) -> list[Task]:
    """Tasks the local day ``day`` owes the user, in canonical rail order.

    The single owner of the question "which tasks does this day owe the user?":
    it excludes soft-deleted and completed rows, applies the OR-shaped day
    predicate, and orders by ``PLANNABLE_ORDER``. The planner's unscheduled rail
    and the Android Today tab both read through here, so the two surfaces cannot
    drift (the web planner's threshold semantics are canonical).

    ``exclude_ids`` drops tasks a caller has already placed elsewhere — the
    planner passes the tasks already on the day's grid. ``filters`` composes the
    shared ``TaskFilter`` narrowing on top of the day predicate, so a caller that
    later wants to narrow (life area, priority, text) does not need a new read.

    Lazy catch-up runs first, with no effect token: the rail always sees the
    rows that should exist today even when the app was closed (the planner's
    materializer precedent). This domain's read is also the Android Today path.
    """
    from app.domains.tasks.materialization import materialize_occurrences

    await materialize_occurrences(db, user_id)
    query = _tasks_query(user_id).where(Task.completed_at.is_(None), _plannable_day_predicate(day))
    query = _apply_task_filter(query, filters)
    if exclude_ids:
        query = query.where(Task.id.not_in(list(exclude_ids)))
    result = await db.execute(query.order_by(*PLANNABLE_ORDER))
    return list(result.scalars().all())


async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user_id, Task.deleted_at.is_(None))
    )
    task = result.scalar_one_or_none()
    if task is None:
        return None
    cnt_result = await db.execute(
        select(sa_func.count(TaskComment.id)).where(TaskComment.task_id == task.id)
    )
    task.comment_count = int(cnt_result.scalar_one())
    return task


async def create_task(
    db: AsyncSession, user_id: str, data: dict, *, emit_effect: bool = True
) -> Task:
    priority = data.get("priority", 3)
    data["sort_rank"] = await assign_initial_rank(db, user_id, priority)
    data["life_area"] = await _resolve_task_life_area(db, user_id, data)
    task = Task(user_id=user_id, **data)
    db.add(task)
    await db.flush()
    logger.info("Task created id=%s user=%s rank=%d", task.id, user_id, task.sort_rank)
    await db.refresh(task)
    await sync_task_notifications(db, task)
    # The lazy materializer creates occurrences from read paths, where declaring
    # a data effect would start a GET-driven invalidation loop; it declares one
    # ``tasks`` effect itself when a job/write asks for it.
    if emit_effect:
        write_effect(EffectResource.tasks)
    return task


# --- Repeating tasks: the internal series anchor ------------------------------
#
# The anchor is never a user-visible noun. It carries the repeat rule and the
# template fields each occurrence copies; every scheduled day gets its own
# ordinary Task row (materialization after today belongs to the lazy
# catch-up/auto-skip tickets). T2 owns only the anchor + today's first row.


def _occurrence_data(series: TaskSeries, on: date) -> dict:
    """The ordinary-task fields one occurrence copies from its anchor."""
    return {
        "title": series.title,
        "description": series.description,
        "priority": series.priority,
        "life_area": series.life_area,
        "goal_id": series.goal_id,
        "estimated_minutes": series.estimated_minutes,
        "effort_level": series.effort_level,
        "effort_category": series.effort_category,
        "scheduled_date": on,
        "scheduled_time": series.scheduled_time,
        "status": "scheduled",
        "series_id": series.id,
    }


async def create_task_series(db: AsyncSession, user_id: str, data: dict, repeat) -> TaskSeries:
    """Create the internal anchor for a repeat rule.

    The first occurrence is the first rule date on or after the user-local
    creation day (never forced to the creation day, so a monthly rule created on
    the 20th starts on the 1st), and that date becomes the anchor the interval
    grid steps from.
    """
    today_d = await today_helper(db, user_id)
    parsed = parse_repeat(repeat)
    if parsed.cadence == CADENCE_QUOTA:
        # A quota names no day: there is no rule to anchor and no first date to
        # derive. ``start_date`` is simply the first day it may be logged on.
        period, target_count = quota_fields_from_repeat(parsed)
        if parsed.until is not None and parsed.until < today_d:
            raise ValueError("repeat rule's end date is in the past")
        cadence = CADENCE_QUOTA
        freq = "weekly" if period == PERIOD_WEEK else "monthly"
        interval, dow_mask, month_day, first = 1, None, None, today_d
        until, count = parsed.until, parsed.count
    else:
        rule, first = anchored_rule_from_repeat(repeat, today=today_d)
        cadence, period, target_count = CADENCE_DATE_SET, None, None
        freq, interval, dow_mask, month_day = (
            rule.freq,
            rule.interval,
            rule.dow_mask,
            rule.month_day,
        )
        until, count = rule.until, rule.count
    life_area = await _resolve_task_life_area(db, user_id, dict(data))
    series = TaskSeries(
        user_id=user_id,
        title=data["title"],
        description=data.get("description"),
        priority=data.get("priority", 3),
        life_area=life_area,
        goal_id=data.get("goal_id"),
        estimated_minutes=data.get("estimated_minutes"),
        effort_level=data.get("effort_level"),
        effort_category=data.get("effort_category"),
        scheduled_time=data.get("scheduled_time"),
        source=data.get("source", "manual"),
        cadence=cadence,
        period=period,
        target_count=target_count,
        freq=freq,
        interval=interval,
        dow_mask=dow_mask,
        month_day=month_day,
        until=until,
        count=count,
        start_date=first,
    )
    db.add(series)
    await db.flush()
    logger.info("Task series created id=%s user=%s cadence=%s", series.id, user_id, series.cadence)
    return series


async def create_task_with_repeat(
    db: AsyncSession, user_id: str, data: dict, repeat
) -> tuple[Task | None, TaskSeries]:
    """Create the anchor and today's occurrence when the rule matches today.

    Returns ``(None, series)`` for a future-start rule: no task row is invented,
    exactly as the spec requires ("rent on the 1st" has no row until the 1st).
    ``materialized_through`` advances to today either way, so later
    materialization resumes from the day the series was created.
    """
    today_d = await today_helper(db, user_id)
    series = await create_task_series(db, user_id, data, repeat)
    task: Task | None = None
    if not is_quota_series(series) and series.start_date == today_d:
        task = await create_task(db, user_id, _occurrence_data(series, today_d))
    series.materialized_through = today_d
    await db.flush()
    return task, series


def _apply_quota_anchor(series: TaskSeries, *, period: str, target_count: int, repeat) -> None:
    """Store a validated quota on the anchor (no rule dates are stored)."""
    parsed = parse_repeat(repeat)
    series.cadence = CADENCE_QUOTA
    series.period = period
    series.target_count = target_count
    series.freq = "weekly" if period == PERIOD_WEEK else "monthly"
    series.interval = 1
    series.dow_mask = None
    series.month_day = None
    series.until = parsed.until
    series.count = parsed.count


def _apply_date_set_anchor(series: TaskSeries, *, rule, first) -> None:
    """Store a validated date-set rule on the anchor (cadence flips back)."""
    series.cadence = CADENCE_DATE_SET
    series.period = None
    series.target_count = None
    series.freq = rule.freq
    series.interval = rule.interval
    series.dow_mask = rule.dow_mask
    series.month_day = rule.month_day
    series.until = rule.until
    series.count = rule.count
    series.start_date = first


async def update_task_series(
    db: AsyncSession, user_id: str, series: TaskSeries, repeat
) -> TaskSeries:
    """Series-addressed rule/target edit and stop (the quota's only edit path).

    A quota has no occurrence row to address, so its target/cadence edits and its
    stop are reached here instead. ``repeat: null`` stops the series; a rule
    flips between quota and fixed days and affects the future only —
    already-written completion rows are history and are never rewritten.
    """
    if repeat is None:
        series.ended_at = datetime.now(UTC)
        await db.flush()
        write_effect(EffectResource.tasks)
        logger.info("Task series stopped id=%s user=%s", series.id, user_id)
        return series

    parsed = parse_repeat(repeat)
    if parsed.cadence == CADENCE_QUOTA:
        period, target_count = quota_fields_from_repeat(parsed)
        _apply_quota_anchor(series, period=period, target_count=target_count, repeat=parsed)
        series.materialized_through = await today_helper(db, user_id)
    else:
        today_d = await today_helper(db, user_id)
        rule, first = anchored_rule_from_repeat(repeat, today=today_d)
        _apply_date_set_anchor(series, rule=rule, first=first)
        # Reconsider today: the new rule's first date may be today.
        reconsider_from = today_d - timedelta(days=1)
        if series.materialized_through is None or series.materialized_through > reconsider_from:
            series.materialized_through = reconsider_from
    await db.flush()
    write_effect(EffectResource.tasks)
    logger.info("Task series edited id=%s user=%s cadence=%s", series.id, user_id, series.cadence)
    return series


async def _quota_completions_spent(
    db: AsyncSession, series: TaskSeries, *, excluding: Task | None = None
) -> int:
    """Completions already counted against a series total (sum of ``quota_count``)."""
    stmt = select(sa_func.coalesce(sa_func.sum(sa_func.coalesce(Task.quota_count, 1)), 0)).where(
        Task.series_id == series.id, Task.status == "done", Task.deleted_at.is_(None)
    )
    if excluding is not None:
        stmt = stmt.where(Task.id != excluding.id)
    return int((await db.execute(stmt)).scalar_one())


async def log_quota_occurrence(
    db: AsyncSession, user_id: str, series: TaskSeries, day: date, count: int = 1
) -> Task:
    """Log quota completions on the local day they happened.

    The completion is an ordinary ``done`` task carrying the target snapshot, so
    every existing task read (board crossed-off, goal effort, done history) works
    without a quota-only branch. There is still **one row per local day** (the
    ``(series_id, scheduled_date)`` unique index is the backstop); a second log on
    the same day increments that row's ``quota_count`` instead of writing a
    duplicate, so "twice today" is one row with count 2 and the counting reads
    sum it. ``count`` is how many completions this log records (default 1).
    """
    if count < 1:
        raise ValueError("a quota log count must be at least 1")
    if not is_quota_series(series):
        raise ValueError("this repeating task is not a quota; log it on its scheduled day")
    if series.ended_at is not None:
        raise ValueError("this quota has been stopped")
    today_d = await today_helper(db, user_id)
    if day > today_d:
        raise ValueError("a quota completion can only be logged for a past or present day")
    if day < series.start_date:
        raise ValueError("that day is before this quota started")
    if series.until is not None and day > series.until:
        raise ValueError("that day is after this quota's end date")
    existing_result = await db.execute(
        select(Task).where(Task.series_id == series.id, Task.scheduled_date == day)
    )
    existing = existing_result.scalar_one_or_none()
    # The series total caps the *sum* of counted completions, so a two-session
    # day cannot run past it (and a day's row replaced by this log is not
    # counted twice).
    was_done = existing is not None and existing.status == "done" and existing.deleted_at is None
    # A revived (skipped or soft-deleted) day starts its count afresh.
    base = (existing.quota_count or 1) if existing is not None and was_done else 0
    spent = await _quota_completions_spent(db, series, excluding=existing) + base
    if series.count is not None:
        remaining = series.count - spent
        if remaining < 1:
            raise ValueError("this quota has reached its total number of completions")
        count = min(count, remaining)
    if existing is not None:
        existing.deleted_at = None
        existing.quota_count = base + count
        existing.quota_target = (
            existing.quota_target
            if was_done and existing.quota_target is not None
            else series.target_count
        )
        # The one status rule: stamps completed_at and clears auto_skipped_at.
        await apply_status_transition(db, existing, "done")
        if existing.completed_at is None or not was_done:
            existing.completed_at = datetime.now(UTC)
        await db.flush()
        await db.refresh(existing)
        write_effect(EffectResource.tasks)
        logger.info(
            "Quota completion counted id=%s series=%s count=%d",
            existing.id,
            series.id,
            existing.quota_count,
        )
        return existing
    data = _occurrence_data(series, day)
    data["status"] = "done"
    data["completed_at"] = datetime.now(UTC)
    data["quota_target"] = series.target_count
    data["quota_count"] = count
    try:
        return await create_task(db, user_id, data)
    except IntegrityError as error:  # a concurrent log for the same day won the race
        raise DuplicateQuotaLogError("this quota was just logged for that day") from error


async def get_owned_series(db: AsyncSession, user_id: str, series_id: str) -> TaskSeries:
    """Load a series anchor the user owns (internal; hidden undo needs it too)."""
    result = await db.execute(
        select(TaskSeries).where(TaskSeries.id == series_id, TaskSeries.user_id == user_id)
    )
    series = result.scalar_one_or_none()
    if series is None:
        raise ValueError("repeating series not found for this task")
    return series


async def update_task_repeat(
    db: AsyncSession, user_id: str, task: Task, repeat
) -> TaskSeries | None:
    """Apply a ``repeat`` value from an update action.

    ``repeat`` present with a rule changes the anchor's rule *from now* (already
    materialized rows keep their dates); ``repeat: null`` on a repeating task is
    the stop signal, stored as ``ended_at``. Full stop/undo semantics belong to
    the lifecycle ticket; this only stores the intent.
    """
    if task.series_id is None:
        if repeat is None:
            return None
        raise ValueError("this task is not part of a repeating series")
    if not is_open_occurrence(task):
        raise ValueError(
            "the repeat rule can only be changed on an open occurrence; "
            "editing this day changes its history only"
        )
    series = await get_owned_series(db, user_id, task.series_id)
    if repeat is None:
        series.ended_at = datetime.now(UTC)
        await db.flush()
        write_effect(EffectResource.tasks)
        logger.info("Task series stopped id=%s user=%s", series.id, user_id)
        return series

    today_d = await today_helper(db, user_id)
    rule, first = anchored_rule_from_repeat(repeat, today=today_d)
    count = rule.count
    if count is not None:
        # ``count`` is a whole-series budget, not a per-anchor one: occurrences
        # already created before the new anchor are already spent. Keeping the
        # remaining budget (at least one, so the edit cannot kill the series)
        # stops a rule edit from restarting a count-limited series.
        spent_result = await db.execute(
            select(sa_func.count())
            .select_from(Task)
            .where(Task.series_id == series.id, Task.scheduled_date < first)
        )
        spent = int(spent_result.scalar_one())
        count = max(1, count - spent)
    series.freq = rule.freq
    series.interval = rule.interval
    series.dow_mask = rule.dow_mask
    series.month_day = rule.month_day
    series.until = rule.until
    series.count = count
    series.start_date = first
    # Reconsider today: the new rule's first date may be today, and the old
    # watermark would otherwise skip it. Existing rows are skipped by the
    # materializer's date-idempotency, so winding back is safe.
    reconsider_from = today_d - timedelta(days=1)
    if series.materialized_through is None or series.materialized_through > reconsider_from:
        series.materialized_through = reconsider_from
    await db.flush()
    write_effect(EffectResource.tasks)
    logger.info("Task series rule updated id=%s user=%s freq=%s", series.id, user_id, series.freq)
    return series


async def restore_series(db: AsyncSession, series: TaskSeries, data: dict) -> TaskSeries:
    """Put the internal anchor back into a previously captured state (hidden undo).

    The inverse of a rule edit, a stop or a from-now template propagation: it
    sets the captured anchor columns directly and declares the ``tasks`` effect.
    Only the rule/end columns and the occurrence template fields are ever
    applied, so a malformed snapshot cannot rewrite ownership or bookkeeping.
    """
    allowed = SERIES_RULE_FIELDS | OCCURRENCE_TEMPLATE_FIELDS
    for key in data.keys() & allowed:
        setattr(series, key, data[key])
    await db.flush()
    logger.info("Task series restored id=%s user=%s", series.id, series.user_id)
    write_effect(EffectResource.tasks)
    return series


async def discard_series(db: AsyncSession, user_id: str, series_id: str) -> list[Task]:
    """Undo the creation of a repeating series: remove its rows and end it.

    The inverse of creating a series (the Assistant create undo) and never a user
    gesture: every not-deleted occurrence is soft-deleted through the ordinary
    ``delete_task`` obligations (reminders cancelled, tasks effect) and the
    anchor's end marker stops the materializer for good. Idempotent by design —
    a second discard finds no live rows and leaves the anchor ended.
    """
    series = await get_owned_series(db, user_id, series_id)
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.series_id == series.id,
            Task.deleted_at.is_(None),
        )
    )
    rows = list(result.scalars().all())
    for task in rows:
        await delete_task(db, task)
    if series.ended_at is None:
        series.ended_at = datetime.now(UTC)
    await db.flush()
    logger.info("Task series discarded id=%s user=%s rows=%d", series.id, user_id, len(rows))
    return rows


def transition_stamps(
    old_status: str | None,
    new_status: str | None,
    *,
    completed_at: datetime | None,
    auto_skipped_at: datetime | None,
    now: datetime | None = None,
    stamp_completed: bool = True,
) -> tuple[datetime | None, datetime | None]:
    """The stamps one status change implies — the one rule every write shares.

    Entering ``done`` stamps ``completed_at`` (one instant) and clears the
    Missed provenance, so a late completion un-misses the day. Leaving ``done``
    clears the completion stamp, and *any* move back to an open status clears
    the system close, so a reopened occurrence can never keep reading as Missed.
    ``stamp_completed=False`` is the restore inverse: it writes the snapshot's
    exact stamps instead of deriving new ones.
    """
    if new_status is None or new_status == old_status or not stamp_completed:
        return completed_at, auto_skipped_at
    if new_status == "done":
        return completed_at or now or datetime.now(UTC), None
    return (None if old_status == "done" else completed_at), None


def completed_at_for_status(
    old_status: str | None, new_status: str | None, current: datetime | None
) -> datetime | None:
    """The ``completed_at`` a status change implies (used by the create seam).

    Delegates to the one transition rule so a created ``done`` task and a row
    moved to ``done`` stamp the same instant.
    """
    completed_at, _ = transition_stamps(
        old_status, new_status, completed_at=current, auto_skipped_at=None
    )
    return completed_at


async def apply_status_transition(
    db: AsyncSession,
    task: Task,
    new_status: str | None,
    *,
    old_status: str | None = None,
    reason: str | None = None,
    metadata: dict | None = None,
    stamp_completed: bool = True,
    force_event: bool = False,
) -> bool:
    """Move a task to ``new_status`` under the one transition rule.

    Every status write — complete, skip, start, schedule, update, defer, restore
    and the bulk verbs that reuse them — lands here, so the completion stamp and
    the Missed provenance cannot drift between paths. ``old_status`` is for
    callers that already wrote their fields (the update/restore seams); it
    defaults to the row's current status. ``force_event`` records the event even
    when the status is unchanged: skip/defer/schedule carry a reason or a plan
    change that belongs in the history ("cancelled because …", "moved from …").
    Returns True when the status moved.

    The caller still owns the write obligations (``_finish_task_write``): this
    only stamps, sets the status, flushes the transition log and, when the
    status is unchanged, leaves the row exactly as it was.
    """
    previous = task.status if old_status is None else old_status
    completed_at, auto_skipped_at = transition_stamps(
        previous,
        new_status,
        completed_at=task.completed_at,
        auto_skipped_at=task.auto_skipped_at,
        stamp_completed=stamp_completed,
    )
    changed = new_status is not None and new_status != previous
    if changed:
        task.status = new_status
    task.completed_at = completed_at
    task.auto_skipped_at = auto_skipped_at
    if not changed and not (force_event and new_status is not None):
        return False
    await db.flush()
    await log_event(
        db,
        task.id,
        task.user_id,
        previous,
        new_status if new_status is not None else previous,
        reason=reason,
        metadata=metadata,
    )
    return changed


async def _finish_task_write(db: AsyncSession, task: Task) -> None:
    """Run the obligations every task write shares after its fields are set.

    Flush, refresh, resync reminders, and declare the ``tasks`` Effect. Both the
    forward write and the restore inverse end here, so the two cannot drift.
    """
    await db.flush()
    await db.refresh(task)
    logger.info("Task updated id=%s user=%s", task.id, task.user_id)
    await sync_task_notifications(db, task)
    write_effect(EffectResource.tasks)


async def _assert_series_date_free(
    db: AsyncSession, task: Task, scheduled_date: date | None
) -> None:
    """Reject an occurrence date already occupied by another row of the series.

    The unique ``(series_id, scheduled_date)`` index deliberately counts
    soft-deleted rows, so this check does too. Raising ``ValueError`` keeps the
    router's 4xx mapping in charge instead of leaking an IntegrityError as a 500.
    """
    if task.series_id is None or scheduled_date is None or scheduled_date == task.scheduled_date:
        return
    clash = await db.execute(
        select(Task.id).where(
            Task.series_id == task.series_id,
            Task.scheduled_date == scheduled_date,
            Task.id != task.id,
        )
    )
    if clash.first() is not None:
        raise ValueError(
            f"{scheduled_date.isoformat()} already has an occurrence of this repeating task"
        )


async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    old_status = task.status
    new_status = data.get("status")
    old_priority = task.priority
    new_priority = data.get("priority")
    goal_changed = "goal_id" in data

    # If priority is changing, re-rank to bottom of new band before applying other fields.
    if new_priority is not None and new_priority != old_priority:
        data["sort_rank"] = await assign_initial_rank(db, task.user_id, new_priority)

    if goal_changed or "life_area" in data:
        data["life_area"] = await _resolve_task_life_area(db, task.user_id, data, task.goal_id)

    if "scheduled_date" in data:
        await _assert_series_date_free(db, task, data.get("scheduled_date"))

    # "Edit from now": a template-field edit on an *open* occurrence also writes
    # the anchor, so future days inherit the change. A resolved row (done,
    # skipped or Missed) is evidence: the write changes that history only.
    propagate_template = is_open_occurrence(task) and bool(set(data) & OCCURRENCE_TEMPLATE_FIELDS)

    # The status is not a plain column write: the one transition rule stamps and
    # logs it, so a reopen through this seam clears the completion stamp exactly
    # as complete/skip/schedule/defer do.
    for key, value in data.items():
        if key != "status":
            setattr(task, key, value)

    if propagate_template:
        series = await get_owned_series(db, task.user_id, task.series_id)
        for key in set(data) & OCCURRENCE_TEMPLATE_FIELDS:
            setattr(series, key, getattr(task, key))

    await apply_status_transition(db, task, new_status, old_status=old_status)
    await _finish_task_write(db, task)
    return task


async def restore_task(db: AsyncSession, task: Task, data: dict) -> Task:
    """Put a task back into a previously captured state.

    The inverse of a write, it sets the snapshot's restorable columns directly
    (the snapshot already carries the exact prior state, including ``sort_rank``
    and ``completed_at``) and then runs the same obligations as the forward
    write through ``_apply_status_transition`` / ``_finish_task_write``.
    """
    old_status = task.status
    new_status = data.get("status")
    for key, value in data.items():
        setattr(task, key, value)
    # The snapshot already carries the exact prior stamps; the rule records the
    # move but must not derive a new completion instant over them.
    await apply_status_transition(
        db, task, new_status, old_status=old_status, stamp_completed=False
    )
    await _finish_task_write(db, task)
    return task


async def delete_task(db: AsyncSession, task: Task) -> None:
    """Soft-delete a task: stamp ``deleted_at`` and cancel its reminders.

    The row is kept so the task can be restored and so its comments and
    transition log survive (ADR-0023). It leaves every read because the base
    task query excludes ``deleted_at IS NOT NULL``.
    """
    task.deleted_at = datetime.now(UTC)
    for kind in TASK_REMINDER_KINDS:
        await cancel_by_ref(db, task.user_id, kind, task.id)
    await db.flush()
    logger.info("Task soft-deleted id=%s user=%s", task.id, task.user_id)
    write_effect(EffectResource.tasks)


async def restore_deleted_tasks(db: AsyncSession, user_id: str, task_ids: list[str]) -> list[Task]:
    """Clear ``deleted_at`` on the named soft-deleted tasks the user owns.

    Re-fetches including soft-deleted rows, so a restore that arrives after a
    purge simply restores nothing. Restored tasks reappear in every read and
    have their reminders rescheduled.
    """
    if not task_ids:
        return []
    result = await db.execute(
        select(Task).where(
            Task.id.in_(task_ids),
            Task.user_id == user_id,
            Task.deleted_at.is_not(None),
        )
    )
    tasks = list(result.scalars().all())
    for task in tasks:
        task.deleted_at = None
    await db.flush()
    for task in tasks:
        await db.refresh(task)
        await sync_task_notifications(db, task)
    logger.info("Tasks restored user=%s count=%d", user_id, len(tasks))
    if tasks:
        write_effect(EffectResource.tasks)
    return tasks


# --- Bulk operations over an already-resolved task set -----------------------
#
# The bulk Capabilities resolve their Task Filter through ``list_matching_tasks``
# and then call one of these, so the domain owns the per-task lifecycle rules and
# the Capability layer owns only the filter and the undo snapshot. Each helper
# reuses its single-task sibling, so a bulk write behaves exactly like N singles
# in one transaction; the ``tasks`` Effect is declared once by the first sibling
# (``emit_effect`` dedupes the token).


async def complete_tasks(db: AsyncSession, tasks: list[Task]) -> list[Task]:
    for task in tasks:
        await complete_task(db, task)
    return tasks


async def update_tasks(db: AsyncSession, tasks: list[Task], data: dict) -> list[Task]:
    for task in tasks:
        # ``update_task`` augments the dict (rank/life area), so each task gets
        # its own copy rather than the previous task's augmented payload.
        await update_task(db, task, dict(data))
    return tasks


async def reschedule_tasks(
    db: AsyncSession, tasks: list[Task], scheduled_date: date, scheduled_time: time | None = None
) -> list[Task]:
    for task in tasks:
        await schedule_task(db, task, scheduled_date, scheduled_time)
    return tasks


async def defer_tasks(
    db: AsyncSession,
    tasks: list[Task],
    new_date: date | None = None,
    reason: str | None = None,
) -> list[Task]:
    for task in tasks:
        await defer_task(db, task, new_date=new_date, reason=reason)
    return tasks


async def delete_tasks(db: AsyncSession, tasks: list[Task]) -> list[Task]:
    for task in tasks:
        await delete_task(db, task)
    return tasks


PURGE_AFTER_DAYS = 30


async def purge_deleted_tasks(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Hard-delete tasks soft-deleted more than ``PURGE_AFTER_DAYS`` ago.

    The FK-ordered delete of dependent rows (comments, transition events, note
    links, Telegram outbound links, planner links) is delegated to the core-owned
    retention seam, so this domain never introspects or writes another domain's
    tables (ADR-0025). Returns the number of tasks purged.
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(days=PURGE_AFTER_DAYS)
    result = await db.execute(
        select(Task.id).where(Task.deleted_at.is_not(None), Task.deleted_at < cutoff)
    )
    task_ids = list(result.scalars().all())
    if not task_ids:
        return 0

    await delete_with_dependents(db, table=Task.__table__, ids=task_ids)
    await db.flush()
    logger.info("Purged soft-deleted tasks count=%d", len(task_ids))
    write_effect(EffectResource.tasks)
    return len(task_ids)


async def _task_reminder_targets(db: AsyncSession, task: Task) -> dict[str, datetime]:
    """Return the notification kind -> UTC send time the task currently warrants.

    A task with an explicit ``scheduled_time`` gets one start reminder; otherwise a
    task with a ``due_date`` gets a single morning nudge. Non-actionable tasks get none.
    """
    if task.status in _TASK_REMINDER_INACTIVE_STATUSES:
        return {}
    if task.scheduled_date and task.scheduled_time:
        tz = await user_tz(db, task.user_id)
        local = datetime.combine(task.scheduled_date, task.scheduled_time, tzinfo=tz)
        return {"task_reminder": local.astimezone(UTC)}
    if task.due_date:
        tz = await user_tz(db, task.user_id)
        local = datetime.combine(task.due_date, time(DUE_REMINDER_HOUR, 0), tzinfo=tz)
        return {"task_due": local.astimezone(UTC)}
    return {}


def _day_label(day: date) -> str:
    """The compact day label an occurrence names in its reminder, e.g. ``Tue, Oct 27``.

    Mirrors ``formatShortDay`` (frontend/src/lib/dates.ts): both runtimes compose
    one label contract, so a card and its reminder cannot name different days.
    """
    return f"{_WEEKDAY_LABELS[day.weekday()]}, {_MONTH_LABELS[day.month - 1]} {day.day}"


def _reminder_title(task: Task, kind: str) -> str:
    """A repeating occurrence's reminder names the day it is about; a one-off keeps the title.

    An undismissed reminder from an earlier day otherwise reads exactly like
    today's. The day is the date the reminder is about — the scheduled day for a
    start reminder, the due day for the morning nudge — derived at sync time, so
    deferring or rescheduling re-composes it through the ordinary reminder sync.
    The row's title is never rewritten.
    """
    if task.series_id is None:
        return task.title
    day = task.scheduled_date if kind == "task_reminder" else task.due_date
    if day is None:
        return task.title
    return f"{task.title} · {_day_label(day)}"


async def sync_task_notifications(
    db: AsyncSession, task: Task, *, now: datetime | None = None
) -> None:
    """Make pending task reminders exactly match the task's current schedule/due state."""
    now = now or datetime.now(UTC)
    targets = await _task_reminder_targets(db, task)
    active = {kind for kind, send_at in targets.items() if send_at > now}
    for kind in TASK_REMINDER_KINDS:
        if kind not in active:
            await cancel_by_ref(db, task.user_id, kind, task.id)
    for kind, send_at in targets.items():
        if kind in active:
            await schedule(
                db,
                task.user_id,
                kind=kind,
                title=_reminder_title(task, kind),
                body=_TASK_REMINDER_BODIES[kind],
                deep_link=f"/tasks?task_id={task.id}",
                send_at=send_at,
                ref_id=task.id,
            )


async def schedule_task(
    db: AsyncSession, task: Task, scheduled_date: date, scheduled_time: time | None = None
) -> Task:
    await _assert_series_date_free(db, task, scheduled_date)
    task.scheduled_date = scheduled_date
    task.scheduled_time = scheduled_time
    # A schedule move is a plan edit: the event records it even when the row was
    # already scheduled (the defer-aware history the coaching read consumes).
    await apply_status_transition(db, task, "scheduled", force_event=True)
    await _finish_task_write(db, task)
    logger.info("Task scheduled id=%s date=%s user=%s", task.id, scheduled_date, task.user_id)
    return task


async def start_task(db: AsyncSession, task: Task) -> Task:
    await apply_status_transition(db, task, "in_progress")
    await _finish_task_write(db, task)
    logger.info("Task started id=%s user=%s", task.id, task.user_id)
    return task


async def complete_task(db: AsyncSession, task: Task) -> Task:
    # Completing an already-Missed occurrence later writes done and clears the
    # provenance through the shared rule, while the historical auto-skip event
    # stays in the task's history (ADR-0038).
    await apply_status_transition(db, task, "done")
    await _finish_task_write(db, task)
    logger.info("Task completed id=%s user=%s", task.id, task.user_id)
    return task


async def skip_task(db: AsyncSession, task: Task, reason: str | None = None) -> Task:
    # A skip may record a reason on a row that is already skipped (the user is
    # stating why it was dropped), so the event is always written.
    await apply_status_transition(db, task, "skipped", reason=reason, force_event=True)
    await _finish_task_write(db, task)
    logger.info("Task skipped id=%s user=%s", task.id, task.user_id)
    return task


async def defer_task(
    db: AsyncSession, task: Task, new_date: date | None = None, reason: str | None = None
) -> Task:
    if task.quota_target is not None:
        # A quota completion records a day that happened; there is no plan to
        # move. Deferring would also un-count it and re-arm the Missed rule.
        raise ValueError(
            "this is a logged completion of a quota, not a planned day; delete it to undo the log"
        )
    original_date = str(task.scheduled_date) if task.scheduled_date else None
    await _assert_series_date_free(db, task, new_date)
    task.deferred_count += 1
    if new_date:
        task.scheduled_date = new_date
        new_status = "scheduled"
    else:
        task.scheduled_date = None
        task.scheduled_time = None
        new_status = "confirmed"
    await apply_status_transition(
        db,
        task,
        new_status,
        reason=reason,
        metadata={"original_date": original_date} if original_date else None,
        force_event=True,
    )
    await _finish_task_write(db, task)
    logger.info("Task deferred id=%s count=%d user=%s", task.id, task.deferred_count, task.user_id)
    return task


async def reorder_task(
    db: AsyncSession,
    task: Task,
    before_task_id: str | None,
    after_task_id: str | None,
) -> Task:
    """Move `task` to a new sort_rank position next to a neighbor.

    Exactly one of before/after must be provided. before = neighbor below
    the new position; after = neighbor above. Auto-promotes priority if
    neighbor is in a different band.
    """
    if (before_task_id is None) == (after_task_id is None):
        raise ValueError("exactly one of before_task_id / after_task_id required")

    neighbor_id = before_task_id or after_task_id
    neighbor_result = await db.execute(
        select(Task).where(Task.id == neighbor_id, Task.user_id == task.user_id)
    )
    neighbor = neighbor_result.scalar_one_or_none()
    if neighbor is None:
        raise LookupError("neighbor task not found")

    target_priority = neighbor.priority
    priority_changed = target_priority != task.priority

    # Find the rank of the task on the *other* side of the gap.
    if after_task_id is not None:
        # Inserting AFTER neighbor — find smallest rank greater than neighbor in same band.
        other_result = await db.execute(
            select(Task.sort_rank)
            .where(
                Task.user_id == task.user_id,
                Task.priority == target_priority,
                Task.sort_rank > neighbor.sort_rank,
                Task.id != task.id,
            )
            .order_by(Task.sort_rank.asc())
            .limit(1)
        )
        other_rank = other_result.scalar_one_or_none()
        if other_rank is None:
            new_rank = neighbor.sort_rank + RANK_STRIDE
        else:
            new_rank = (neighbor.sort_rank + other_rank) // 2
            if new_rank == neighbor.sort_rank or new_rank == other_rank:
                # Gap collapsed; rebalance.
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                # Re-fetch neighbor's new rank after rebalance and recompute.
                await db.refresh(neighbor)
                other_result = await db.execute(
                    select(Task.sort_rank)
                    .where(
                        Task.user_id == task.user_id,
                        Task.priority == target_priority,
                        Task.sort_rank > neighbor.sort_rank,
                        Task.id != task.id,
                    )
                    .order_by(Task.sort_rank.asc())
                    .limit(1)
                )
                other_rank = other_result.scalar_one_or_none()
                new_rank = (
                    (neighbor.sort_rank + other_rank) // 2
                    if other_rank is not None
                    else neighbor.sort_rank + RANK_STRIDE
                )
                if priority_changed and old_priority != target_priority:
                    pass  # already updated above
    else:
        # before_task_id provided: inserting BEFORE neighbor.
        other_result = await db.execute(
            select(Task.sort_rank)
            .where(
                Task.user_id == task.user_id,
                Task.priority == target_priority,
                Task.sort_rank < neighbor.sort_rank,
                Task.id != task.id,
            )
            .order_by(Task.sort_rank.desc())
            .limit(1)
        )
        other_rank = other_result.scalar_one_or_none()
        if other_rank is None:
            new_rank = neighbor.sort_rank // 2
            if new_rank <= 0:
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                await db.refresh(neighbor)
                new_rank = neighbor.sort_rank // 2
        else:
            new_rank = (neighbor.sort_rank + other_rank) // 2
            if new_rank == neighbor.sort_rank or new_rank == other_rank:
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                await db.refresh(neighbor)
                other_result = await db.execute(
                    select(Task.sort_rank)
                    .where(
                        Task.user_id == task.user_id,
                        Task.priority == target_priority,
                        Task.sort_rank < neighbor.sort_rank,
                        Task.id != task.id,
                    )
                    .order_by(Task.sort_rank.desc())
                    .limit(1)
                )
                other_rank = other_result.scalar_one_or_none()
                new_rank = (
                    (neighbor.sort_rank + other_rank) // 2
                    if other_rank is not None
                    else neighbor.sort_rank // 2
                )

    # Apply priority change + new rank.
    if priority_changed and task.priority != target_priority:
        old = task.priority
        task.priority = target_priority
        await log_event(
            db,
            task.id,
            task.user_id,
            task.status,
            task.status,
            reason="priority_changed_via_reorder",
            metadata={"from_priority": old, "to_priority": target_priority},
        )
    task.sort_rank = new_rank
    await db.flush()
    await db.refresh(task)
    logger.info(
        "Task reordered id=%s priority=%d rank=%d user=%s",
        task.id,
        task.priority,
        task.sort_rank,
        task.user_id,
    )
    write_effect(EffectResource.tasks)
    return task


async def list_tasks_for_week(
    db: AsyncSession, user_id: str, week_start: date, filters: TaskFilter | None = None
) -> list[Task]:
    """The Tasks week read.

    Lazy catch-up runs first (no effect token) so the week the user opens always
    contains the recurring occurrences that should exist through today.
    """
    from app.domains.tasks.materialization import materialize_occurrences

    await materialize_occurrences(db, user_id)
    query = _apply_task_filter(_week_query(user_id, week_start), filters).order_by(
        Task.scheduled_date, Task.priority, Task.sort_rank
    )
    query = _with_comment_counts(query)
    result = await db.execute(query)
    tasks = _hydrate_rows(result.all())
    logger.debug("Listed week tasks user=%s start=%s count=%d", user_id, week_start, len(tasks))
    return tasks


async def count_tasks_for_week(
    db: AsyncSession, user_id: str, week_start: date, filters: TaskFilter | None = None
) -> int:
    query = _apply_task_filter(_week_query(user_id, week_start), _view_count_filter(filters))
    return await _count_tasks(db, query)


async def list_backlog(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> list[Task]:
    today_d = await today_helper(db, user_id)
    query = _apply_task_filter(_backlog_query(user_id, today_d), filters).order_by(
        Task.priority, Task.sort_rank
    )
    query = _with_comment_counts(query)
    result = await db.execute(query)
    tasks = _hydrate_rows(result.all())
    logger.debug("Listed backlog user=%s count=%d", user_id, len(tasks))
    return tasks


async def count_backlog(db: AsyncSession, user_id: str, filters: TaskFilter | None = None) -> int:
    today_d = await today_helper(db, user_id)
    query = _apply_task_filter(_backlog_query(user_id, today_d), _view_count_filter(filters))
    return await _count_tasks(db, query)


BOARD_WINDOW_DAYS = 30


async def _board_cutoff(db: AsyncSession, user_id: str):
    # User-facing 30-day cutoff — anchor in user's local date, then convert to
    # the UTC instant of midnight-local for comparison against UTC `completed_at`.
    today_d = await today_helper(db, user_id)
    cutoff_date = today_d - timedelta(days=BOARD_WINDOW_DAYS)
    cutoff, _ = await day_bounds(db, user_id, cutoff_date)
    return cutoff


def _board_bucket_conditions(cutoff) -> dict[str, tuple]:
    return {
        "pending_review": (Task.status == "pending_review",),
        "confirmed": (Task.status == "confirmed",),
        "scheduled": (Task.status == "scheduled",),
        "in_progress": (Task.status == "in_progress",),
        "done": (Task.status == "done", Task.completed_at >= cutoff),
        "skipped": (Task.status == "skipped", Task.updated_at >= cutoff),
    }


async def list_board_tasks(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> dict[str, list[Task]]:
    cutoff = await _board_cutoff(db, user_id)
    buckets: dict[str, list[Task]] = {}
    for name, conds in _board_bucket_conditions(cutoff).items():
        query = _apply_task_filter(_tasks_query(user_id).where(*conds), filters)
        query = query.order_by(Task.priority, Task.sort_rank)
        query = _with_comment_counts(query)
        res = await db.execute(query)
        buckets[name] = _hydrate_rows(res.all())
    return buckets


async def count_board_tasks(
    db: AsyncSession, user_id: str, filters: TaskFilter | None = None
) -> int:
    cutoff = await _board_cutoff(db, user_id)
    total = 0
    for conds in _board_bucket_conditions(cutoff).values():
        query = _apply_task_filter(_tasks_query(user_id).where(*conds), _view_count_filter(filters))
        total += await _count_tasks(db, query)
    return total
