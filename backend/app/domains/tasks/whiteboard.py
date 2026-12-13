"""The one whiteboard read (#219).

The board is a **view over tasks**, never a second store: zone comes from
``scheduled_date``, order from the per-user nullable ``board_rank`` (and, for
SOMEDAY, the deterministic Coach comparator below), and tint from
``note_color``. This module owns that read — zone membership, carried markers,
per-zone order, the drawer's derived mode and its one-line reasons — so later
board tickets (#220–#223) can reuse the helpers without growing ``service.py``.

It is a named read (like ``service.plannable_tasks``): besides the lazy
recurring-occurrence catch-up it performs no writes, creates no signal state,
calls no LLM, and imports no coaching. The catch-up declares no data effect, so
a board GET cannot start a query-invalidation loop.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, cast
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, to_local, user_tz
from app.core.time import today as today_helper
from app.domains.tasks.auto_skip import missed_evidence
from app.domains.tasks.models import CLOSED_STATUSES, OPEN_STATUSES, Task
from app.domains.tasks.quota import quota_statuses
from app.domains.tasks.schemas import (
    AddedBy,
    BoardCard,
    BoardCounts,
    BoardEvidence,
    BoardZone,
    BoardZones,
    CoachOrderEntry,
    NoteColor,
    OrderMode,
    QuotaCard,
    WhiteboardRead,
)

# "Open" is ``models.OPEN_STATUSES``. SOMEDAY reuses the existing backlog
# predicate (``confirmed | pending_review``), so the board and the backlog read
# agree on what is parked.
SOMEDAY_STATUSES = ("confirmed", "pending_review")

THIS_WEEK_DAYS = 7

# Coach order is deterministic and explainable: due within the next seven days
# first, then age parked, then moves, then quick wins, then the stable age/id
# tie-break. The reason thresholds name when a key is worth stating.
COACH_DUE_SOON_DAYS = 7
COACH_STALE_DAYS = 14
COACH_QUICK_WIN_MINUTES = 30


# --- Pure helpers ------------------------------------------------------------


def bucket_of(task: Task, day: date) -> Literal["today", "this_week", "someday"] | None:
    """The one zone rule for an open card, shared by the read and the write.

    A card scheduled today or earlier is TODAY (carried), one inside the next
    seven days is THIS WEEK, and one scheduled further ahead is SOMEDAY: it
    keeps its date but is not on this week's board. An unscheduled card is
    SOMEDAY only while parked (``confirmed | pending_review``). Closed cards
    belong to no zone.
    """
    if task.status in CLOSED_STATUSES:
        return None
    if task.scheduled_date is not None:
        if task.scheduled_date <= day:
            return "today"
        if task.scheduled_date <= day + timedelta(days=THIS_WEEK_DAYS):
            return "this_week"
        return "someday"
    if task.status in SOMEDAY_STATUSES:
        return "someday"
    return None


def carried_days(day: date, scheduled_date: date | None) -> int:
    """How many days a TODAY card has been waiting, 0 when it is scheduled today."""
    if scheduled_date is None or scheduled_date >= day:
        return 0
    return (day - scheduled_date).days


def parked_days(day: date, created_at: datetime, tz: ZoneInfo) -> int:
    """Age in the user's local days; clamped at 0 so a clock skew cannot go negative."""
    return max(0, (day - to_local(created_at, tz).date()).days)


def _rank_key(task: Task) -> tuple[bool, int]:
    """``board_rank`` ascending with nulls last (null = never manually placed)."""
    return (task.board_rank is None, task.board_rank if task.board_rank is not None else 0)


def _scheduled_time_key(task: Task) -> tuple[bool, time]:
    return (task.scheduled_time is None, task.scheduled_time or time.min)


def _due_key(day: date, due_date: date | None) -> tuple[int, date]:
    """Due within the next seven days first; then due date ascending, undated last."""
    horizon = day + timedelta(days=COACH_DUE_SOON_DAYS)
    if due_date is not None and due_date <= horizon:
        return (0, due_date)
    return (1, due_date or date.max)


def coach_sort_key(task: Task, day: date, tz: ZoneInfo) -> tuple:
    """The deterministic lexicographic SOMEDAY comparator (no LLM, no shuffle)."""
    return (
        *_due_key(day, task.due_date),
        -parked_days(day, task.created_at, tz),
        -task.deferred_count,
        task.estimated_minutes is None,
        task.estimated_minutes if task.estimated_minutes is not None else 0,
        task.created_at,
        task.id,
    )


def coach_reason(task: Task, day: date, tz: ZoneInfo) -> str:
    """One honest line derived from the card's first distinguishing key.

    The wording stays plain and never shames: no "overdue", no red, no score.
    """
    due_date = task.due_date
    if due_date is not None and due_date <= day + timedelta(days=COACH_DUE_SOON_DAYS):
        delta = (due_date - day).days
        if delta == -1:
            return "Due yesterday"
        if delta < 0:
            return f"Due {abs(delta)} days ago"
        if delta == 0:
            return "Due today"
        if delta == 1:
            return "Due tomorrow"
        return f"Due in {delta} days"

    parked = parked_days(day, task.created_at, tz)
    if parked >= COACH_STALE_DAYS:
        return f"Parked {parked} days"
    if task.deferred_count > 0:
        return f"Moved {task.deferred_count}×"
    if task.estimated_minutes is not None and task.estimated_minutes <= COACH_QUICK_WIN_MINUTES:
        return f"Quick win · {task.estimated_minutes} min"
    return "Oldest parked"


def order_someday(tasks: list[Task], day: date, tz: ZoneInfo, order_mode: OrderMode) -> list[Task]:
    """SOMEDAY in the selected mode: My order = rank, Coach order = comparator."""
    if order_mode == "mine":
        return sorted(tasks, key=lambda task: (*_rank_key(task), task.created_at, task.id))
    return sorted(tasks, key=lambda task: coach_sort_key(task, day, tz))


# --- The read ----------------------------------------------------------------


def _utc_instant(value: datetime | None) -> datetime | None:
    """Serialize a stored naive-UTC instant with an offset so the UI converts it.

    The crossed-off time is rendered in the user's local clock; a naive string
    would be read as browser-local and land hours off.
    """
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _card(task: Task, zone: BoardZone, day: date, tz: ZoneInfo) -> BoardCard:
    return BoardCard(
        task_id=task.id,
        status=task.status,
        reference=f"T-{task.reference_number}",
        title=task.title,
        zone=zone,
        created_at=_utc_instant(task.created_at),
        life_area=task.life_area,
        estimated_minutes=task.estimated_minutes,
        scheduled_date=task.scheduled_date,
        scheduled_time=task.scheduled_time,
        due_date=task.due_date,
        completed_at=_utc_instant(task.completed_at),
        deferred_count=task.deferred_count,
        carried_days=carried_days(day, task.scheduled_date) if zone == "today" else 0,
        board_rank=task.board_rank,
        note_color=cast(NoteColor | None, task.note_color),
        added_by=cast(AddedBy | None, task.added_by),
        # A recurring occurrence says so, quietly. The property reads the eagerly
        # loaded anchor and never triggers IO.
        repeat_label=task.repeat_label,
        # The series identity survives a stop, so the card can still name the
        # occurrence's own day after the repeat is removed.
        series_id=task.series_id,
    )


def _order_crossed_off(tasks: list[Task]) -> list[Task]:
    """Newest done time first; identical instants tie-break by id ascending."""
    ordered = sorted(tasks, key=lambda task: task.id)
    ordered.sort(key=lambda task: task.completed_at, reverse=True)
    return ordered


async def read_whiteboard(
    db: AsyncSession,
    user_id: str,
    *,
    day: date | None = None,
    order: OrderMode | None = None,
) -> WhiteboardRead:
    """The one board read: four zones, counts, carried markers and drawer order.

    ``day`` defaults to the user-local today through the Clock; an explicit date
    is still interpreted as that user-local day. ``order`` is the caller's
    override; when omitted it is derived — My order once any SOMEDAY card has a
    rank, otherwise Coach order. Lazy recurring catch-up runs first (no effect
    token, the Planner's materializer precedent), so the board always answers
    with the occurrences that should exist through today; nothing else writes.
    """
    from app.domains.tasks.materialization import materialize_occurrences

    await materialize_occurrences(db, user_id)
    tz = await user_tz(db, user_id)
    if day is None:
        day = await today_helper(db, user_id)
    day_start, day_end = await day_bounds(db, user_id, day)

    open_tasks = list(
        (
            await db.execute(
                select(Task).where(
                    Task.user_id == user_id,
                    Task.deleted_at.is_(None),
                    Task.status.in_(OPEN_STATUSES),
                )
            )
        )
        .scalars()
        .all()
    )
    # A task the owner skipped today stays on screen 1 (dimmed, with Restore);
    # it leaves tomorrow. A system-closed Missed occurrence is not "skipped by
    # the owner" and never shows here.
    skipped_today = list(
        (
            await db.execute(
                select(Task).where(
                    Task.user_id == user_id,
                    Task.deleted_at.is_(None),
                    Task.status == "skipped",
                    Task.auto_skipped_at.is_(None),
                    Task.scheduled_date <= day,
                    Task.updated_at >= day_start,
                    Task.updated_at < day_end,
                )
            )
        )
        .scalars()
        .all()
    )
    crossed_tasks = list(
        (
            await db.execute(
                select(Task).where(
                    Task.user_id == user_id,
                    Task.deleted_at.is_(None),
                    Task.status == "done",
                    Task.completed_at.is_not(None),
                    Task.completed_at >= day_start,
                    Task.completed_at < day_end,
                )
            )
        )
        .scalars()
        .all()
    )

    today_tasks: list[Task] = list(skipped_today)
    this_week_tasks: list[Task] = []
    someday_tasks: list[Task] = []
    for task in open_tasks:
        bucket = bucket_of(task, day)
        if bucket == "today":
            today_tasks.append(task)
        elif bucket == "this_week":
            this_week_tasks.append(task)
        elif bucket == "someday":
            someday_tasks.append(task)

    if order is not None:
        order_mode: OrderMode = order
    elif any(task.board_rank is not None for task in someday_tasks):
        order_mode = "mine"
    else:
        order_mode = "coach"

    today_tasks.sort(key=lambda task: (*_rank_key(task), task.created_at, task.id))
    this_week_tasks.sort(
        key=lambda task: (
            task.scheduled_date,
            *_scheduled_time_key(task),
            *_rank_key(task),
            task.created_at,
            task.id,
        )
    )
    someday_tasks = order_someday(someday_tasks, day, tz, order_mode)
    crossed_tasks = _order_crossed_off(crossed_tasks)

    zones = BoardZones(
        today=[_card(task, "today", day, tz) for task in today_tasks],
        this_week=[_card(task, "this_week", day, tz) for task in this_week_tasks],
        someday=[_card(task, "someday", day, tz) for task in someday_tasks],
        crossed_off=[_card(task, "crossed_off", day, tz) for task in crossed_tasks],
    )
    counts = BoardCounts(
        today=len(zones.today),
        this_week=len(zones.this_week),
        someday=len(zones.someday),
        crossed_off=len(zones.crossed_off),
    )
    coach_order = (
        [
            CoachOrderEntry(task_id=task.id, reason=coach_reason(task, day, tz))
            for task in someday_tasks
        ]
        if order_mode == "coach"
        else None
    )

    # A quota is a derived card, not a row: it appears while its period target is
    # unmet and leaves the board once met (the week line still states the count).
    quotas = [
        QuotaCard.from_status(status)
        for status in await quota_statuses(db, user_id, day=day, include_met=False)
    ]

    # A Missed occurrence leaves the open zones by design; this derived line keeps
    # the evidence honest without a new status or a score. It runs after the
    # lazy catch-up (which applies the Missed rule), so today's read is current.
    evidence = [
        BoardEvidence(
            series_id=entry.series_id,
            title=entry.title,
            missed=entry.missed,
            owed=entry.owed,
            last_missed_on=entry.last_missed_on,
        )
        for entry in await missed_evidence(db, user_id, day=day)
    ]

    return WhiteboardRead(
        date=day,
        order_mode=order_mode,
        zones=zones,
        counts=counts,
        coach_order=coach_order,
        quotas=quotas,
        evidence=evidence,
    )
