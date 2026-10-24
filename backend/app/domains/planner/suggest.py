"""The deterministic suggested plan for the board → Planner handoff (#4, round 4).

The whiteboard hands over TODAY's cards and the web Planner renders them as grey
ghost blocks at these suggested times; nothing is booked until the user accepts
a block. This module is the planner domain's own packer — no LLM, no validator,
no slot/notification/audit writes — so the handoff is instant and reproducible.

The user-approved rule:

- **Start.** For the user's today, start at the next 5-minute mark from the
  local "now" (so a suggestion never begins in the past, QA F-01/F-02). Any
  other day starts at 09:00 local; that is what a future-day preview means, and
  no surface asks for a past day.
- **Duration.** The task's ``estimated_minutes``, defaulting to 30 and floored
  at 5. Nothing is rounded beyond the initial 5-minute start.
- **Packing.** Candidates are packed in the given order, each into the earliest
  free interval at or after the previous block that fits it. Planned or
  in-progress slots that have an end, and timed Google Calendar events, are
  immovable. All-day GCal events do not block: they carry no busy hours to
  reserve, so they are skipped deliberately.
- **Shape.** Only ``block_type="task"`` blocks are emitted — never a break or a
  padding block. A task that cannot fit before 22:00 local is reported in
  ``skipped_tasks`` with one fixed reason; later tasks still try the remaining
  room, and the user's order is preserved among everything placed.

Every instant goes through the user-local clock seam (ADR-0008): stored values
are UTC, and the returned windows are wall-clock ``HH:MM`` strings in the
user's timezone.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import now as user_now
from app.core.time import to_local, user_tz
from app.domains.planner.compute_day import compute_day
from app.domains.planner.handoff import select_tasks_in_order
from app.domains.planner.schemas import (
    DayPlan,
    SuggestedBlockOut,
    SuggestedPlanOut,
    SuggestedTaskOut,
    TaskSummaryOut,
)

DEFAULT_TASK_MINUTES = 30
MIN_TASK_MINUTES = 5
START_ROUNDING_MINUTES = 5
OTHER_DAY_START = time(9, 0)
DAY_END = time(22, 0)
SKIPPED_REASON = "No room left today."

#: Slot statuses that reserve time. Done/missed/cancelled blocks are history.
_BLOCKING_STATUSES = frozenset({"planned", "in_progress"})

Interval = tuple[datetime, datetime]


def _ceil_to_start_mark(moment: datetime) -> datetime:
    """The next 5-minute wall-clock mark at or after ``moment``."""
    floored = moment.replace(
        minute=moment.minute - moment.minute % START_ROUNDING_MINUTES,
        second=0,
        microsecond=0,
    )
    if floored >= moment:
        return floored
    return floored + timedelta(minutes=START_ROUNDING_MINUTES)


def _task_minutes(task: TaskSummaryOut) -> int:
    """The task's block length: its estimate, defaulting to 30 and floored at 5."""
    estimate = task.estimated_minutes
    if estimate is None:
        estimate = DEFAULT_TASK_MINUTES
    return max(MIN_TASK_MINUTES, estimate)


def _blocking_intervals(day_plan: DayPlan, tz: ZoneInfo) -> list[Interval]:
    """The day's immovable busy intervals, as user-local wall-clock instants."""
    intervals: list[Interval] = []
    for block in day_plan.scheduled_blocks:
        if block.status not in _BLOCKING_STATUSES:
            continue
        if block.ends_at is None:
            # An open-ended running focus session reserves no known interval.
            continue
        intervals.append((to_local(block.starts_at, tz), to_local(block.ends_at, tz)))
    for event in day_plan.gcal_events:
        if event.get("all_day"):
            # All-day events occupy no hours to reserve; deliberately skipped.
            continue
        start, end = event.get("start_dt"), event.get("end_dt")
        if start is None or end is None:
            continue
        intervals.append((to_local(start, tz), to_local(end, tz)))
    return intervals


def _earliest_fit(
    cursor: datetime, minutes: int, blocking: list[Interval], day_end: datetime
) -> datetime | None:
    """The earliest start at/after ``cursor`` whose block misses every interval."""
    duration = timedelta(minutes=minutes)
    candidate = cursor
    for start, end in sorted(blocking):
        if end <= candidate:
            continue
        if candidate + duration <= start:
            break
        candidate = max(candidate, end)
    if candidate + duration > day_end:
        return None
    return candidate


def _wall_clock(moment: datetime) -> str:
    return moment.strftime("%H:%M")


async def build_suggested_plan(
    db: AsyncSession, user_id: str, day: date, task_ids: list[str] | None
) -> SuggestedPlanOut:
    """Suggest deterministic task blocks for ``day``, without writing anything.

    ``task_ids`` is the board's ordered selection; absent, the computed day's
    unscheduled tasks (in the tasks domain's computed order) are the candidates.
    A foreign/unknown id raises ``LookupError`` (the route maps it to 422).
    """
    tz = await user_tz(db, user_id)
    day_plan = await compute_day(db, user_id, day)
    if task_ids is not None:
        day_plan = await select_tasks_in_order(db, user_id, day_plan, task_ids)
    candidates: list[TaskSummaryOut] = day_plan.unscheduled_tasks

    now_local = await user_now(db, user_id)
    if day == now_local.date():
        start = _ceil_to_start_mark(now_local)
    else:
        start = datetime.combine(day, OTHER_DAY_START, tzinfo=tz)
    day_end = datetime.combine(day, DAY_END, tzinfo=tz)

    blocking = _blocking_intervals(day_plan, tz)
    blocks: list[SuggestedBlockOut] = []
    skipped: list[SuggestedTaskOut] = []
    cursor = start
    for task in candidates:
        minutes = _task_minutes(task)
        slot_start = _earliest_fit(cursor, minutes, blocking, day_end)
        if slot_start is None:
            skipped.append(SuggestedTaskOut(task_id=task.id, reasoning=SKIPPED_REASON))
            continue
        slot_end = slot_start + timedelta(minutes=minutes)
        blocks.append(
            SuggestedBlockOut(
                starts_at=_wall_clock(slot_start),
                ends_at=_wall_clock(slot_end),
                block_type="task",
                life_area=task.life_area,
                task_ids=[task.id],
            )
        )
        cursor = slot_end

    return SuggestedPlanOut(date=day, blocks=blocks, skipped_tasks=skipped)
