"""The board's single write (#220).

One gesture per call — ``place`` (zone, with optional before/after neighbours),
``color`` or ``restore`` — applied through the tasks domain's ordinary write
obligations (status-transition log, reminder resync, ``tasks`` Effect) and
captured as an undo snapshot for the existing ``tasks.restore`` capability. The
board never writes ``done`` (cross-off owns completion) and never changes
``priority``, ``sort_rank``, ``life_area`` or the title.

Zone membership mirrors the read in ``whiteboard.py`` and shares its constants,
so the write and the read cannot drift. Rank placement is a midpoint inside the
destination zone, appending after the largest rank when no neighbour is given;
the zone's ranks are renumbered within the same order when a gap collapses or
when unranked cards would otherwise sort after the new card.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.serialization import snapshot_touched
from app.domains.tasks import service
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import NoteColor
from app.domains.tasks.whiteboard import CLOSED_STATUSES, SOMEDAY_STATUSES, THIS_WEEK_DAYS

PlaceZone = Literal["today", "this_week", "someday"]
Gesture = Literal["place", "color", "restore"]

PLACE_ZONES: frozenset[str] = frozenset({"today", "this_week", "someday"})

#: The gesture's restorable columns. ``place`` ranks in every destination zone,
#: ``color`` writes only the tint, ``restore`` clears the done-stamp and status.
_PLACE_FIELDS = frozenset({"status", "scheduled_date", "scheduled_time"})
_PLACE_RANK_FIELD = frozenset({"board_rank"})


@dataclass(frozen=True)
class BoardWriteResult:
    """The updated card plus the ``tasks.restore`` params that undo the gesture."""

    task: Task
    undo_params: dict[str, Any]


def zone_of(task: Task, day: date) -> PlaceZone | None:
    """The destination zone a card sits in, mirroring the board read.

    Crossed-off and skipped cards are not drop targets, and a card scheduled
    beyond the next seven days belongs to no board zone.
    """
    if task.status in CLOSED_STATUSES:
        return None
    if task.scheduled_date is not None:
        if task.scheduled_date <= day:
            return "today"
        if task.scheduled_date <= day + timedelta(days=THIS_WEEK_DAYS):
            return "this_week"
        return None
    if task.status in SOMEDAY_STATUSES:
        return "someday"
    return None


# --- Rank placement ----------------------------------------------------------


def _rank_key(task: Task) -> tuple[bool, int]:
    """``board_rank`` ascending with nulls last (null = never manually placed)."""
    return (task.board_rank is None, task.board_rank if task.board_rank is not None else 0)


def _scheduled_time_key(task: Task) -> tuple[bool, time]:
    return (task.scheduled_time is None, task.scheduled_time or time.min)


def _ordered_zone(tasks: list[Task], zone: PlaceZone) -> list[Task]:
    """The destination zone in the order the read renders it."""
    if zone == "this_week":
        return sorted(
            tasks,
            key=lambda task: (
                task.scheduled_date,
                *_scheduled_time_key(task),
                *_rank_key(task),
                task.created_at,
                task.id,
            ),
        )
    return sorted(tasks, key=lambda task: (*_rank_key(task), task.created_at, task.id))


async def _open_tasks(db: AsyncSession, user_id: str) -> list[Task]:
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status.not_in(CLOSED_STATUSES),
        )
    )
    return list(result.scalars().all())


async def _zone_tasks(
    db: AsyncSession, user_id: str, day: date, zone: PlaceZone, *, exclude_task_id: str
) -> list[Task]:
    return _ordered_zone(
        [
            task
            for task in await _open_tasks(db, user_id)
            if task.id != exclude_task_id and zone_of(task, day) == zone
        ],
        zone,
    )


async def _rebalance_zone(db: AsyncSession, ordered: list[Task]) -> None:
    """Re-number the zone by ``RANK_STRIDE`` in its current render order.

    Sibling ranks are not captured by the gesture's undo snapshot (the same
    deliberate limit as the priority-band reorder in ``service.py``); the
    relative order they encode is preserved.
    """
    for index, task in enumerate(ordered, start=1):
        task.board_rank = index * service.RANK_STRIDE
    await db.flush()


async def _load_neighbour(
    db: AsyncSession,
    user_id: str,
    task_id: str | None,
    *,
    moving_task_id: str,
    zone: PlaceZone,
    day: date,
    field: str,
) -> Task | None:
    if task_id is None:
        return None
    if task_id == moving_task_id:
        raise ValueError(f"{field} cannot be the task being placed")
    neighbour = await service.get_task(db, user_id, task_id)
    if neighbour is None:
        raise LookupError(f"Neighbour task not found: {task_id}")
    if zone_of(neighbour, day) != zone:
        raise ValueError(f"{field} must be a card in the destination zone")
    return neighbour


async def _place_rank(
    db: AsyncSession,
    user_id: str,
    day: date,
    zone: PlaceZone,
    *,
    moving_task_id: str,
    before_task_id: str | None,
    after_task_id: str | None,
) -> int:
    """The ``board_rank`` for a card placed in ``zone``, rebalancing on collapse.

    ``after_task_id`` is the neighbour above the drop and ``before_task_id`` the
    neighbour below. With neither, the card appends after the zone's largest
    rank. Unranked zone cards are pulled into the rank space first, because a
    rank always sorts before a null in the read.
    """
    after = await _load_neighbour(
        db,
        user_id,
        after_task_id,
        moving_task_id=moving_task_id,
        zone=zone,
        day=day,
        field="after_task_id",
    )
    before = await _load_neighbour(
        db,
        user_id,
        before_task_id,
        moving_task_id=moving_task_id,
        zone=zone,
        day=day,
        field="before_task_id",
    )
    ordered = await _zone_tasks(db, user_id, day, zone, exclude_task_id=moving_task_id)
    positions = {task.id: index for index, task in enumerate(ordered)}
    if after is not None and before is not None and positions[after.id] >= positions[before.id]:
        raise ValueError("after_task_id must sit above before_task_id")

    if after is not None:
        target = positions[after.id] + 1
    elif before is not None:
        target = positions[before.id]
    else:
        target = len(ordered)

    if any(task.board_rank is None for task in ordered):
        await _rebalance_zone(db, ordered)

    if not ordered:
        return service.RANK_STRIDE
    if target >= len(ordered):
        return ordered[-1].board_rank + service.RANK_STRIDE
    if target == 0:
        return ordered[0].board_rank - service.RANK_STRIDE
    above, below = ordered[target - 1], ordered[target]
    if below.board_rank - above.board_rank <= 1:
        await _rebalance_zone(db, ordered)
    return (above.board_rank + below.board_rank) // 2


# --- Gestures ----------------------------------------------------------------


def _place_writes_rank(
    zone: PlaceZone, before_task_id: str | None, after_task_id: str | None
) -> bool:
    """TODAY and THIS WEEK always carry a position; SOMEDAY only when asked.

    Dragging a card into SOMEDAY without a position is the unschedule gesture,
    so the card keeps its rank (decision D4) and the drawer's mode does not flip
    to My order. A positioned drop into the drawer writes a rank for #223.
    """
    return zone in ("today", "this_week") or bool(before_task_id or after_task_id)


async def _place(
    db: AsyncSession,
    task: Task,
    *,
    day: date,
    zone: PlaceZone,
    before_task_id: str | None,
    after_task_id: str | None,
    on_date: date | None = None,
) -> None:
    if task.status in CLOSED_STATUSES:
        raise ValueError("Only an open card can be placed; restore a crossed-off card first")

    rank: int | None = None
    if _place_writes_rank(zone, before_task_id, after_task_id):
        rank = await _place_rank(
            db,
            task.user_id,
            day,
            zone,
            moving_task_id=task.id,
            before_task_id=before_task_id,
            after_task_id=after_task_id,
        )

    if rank is not None:
        task.board_rank = rank

    if zone == "today":
        if task.scheduled_date is not None and task.scheduled_date <= day:
            # A drop inside TODAY is rank-only: a carried card keeps its day
            # (and time), so its "carried N days" mark survives instead of
            # silently re-dating to today. ``update_task`` still runs the
            # shared flush/reminder/effect obligations.
            await service.update_task(db, task, {})
        else:
            await service.schedule_task(db, task, scheduled_date=day)
    elif zone == "this_week":
        # The board's default slot is tomorrow; the Planner owns exact days.
        # A coach suggestion that names the card's due date passes it here, so
        # "Add to this week" lands on the real deadline day, not blindly tomorrow.
        await service.schedule_task(db, task, scheduled_date=on_date or day + timedelta(days=1))
    else:
        # The board's unschedule rule, not ``defer_task``: clearing the day must
        # not bump ``deferred_count``.
        await service.update_task(
            db,
            task,
            {
                "scheduled_date": None,
                "scheduled_time": None,
                "status": "confirmed",
            },
        )


async def _color(db: AsyncSession, task: Task, color: NoteColor | None) -> None:
    await service.update_task(db, task, {"note_color": color})


async def _restore(db: AsyncSession, task: Task) -> None:
    if task.status != "done":
        raise ValueError("Only a crossed-off card can be restored")
    new_status = "scheduled" if task.scheduled_date is not None else "confirmed"
    # ``restore_task`` runs the same transition-log and reminder obligations as
    # the ordinary update path; it never writes ``done`` forward.
    await service.restore_task(db, task, {"status": new_status, "completed_at": None})


async def board_update(
    db: AsyncSession,
    user_id: str,
    *,
    day: date,
    task_id: str,
    gesture: Gesture,
    zone: PlaceZone | None = None,
    before_task_id: str | None = None,
    after_task_id: str | None = None,
    color: NoteColor | None = None,
    on_date: date | None = None,
) -> BoardWriteResult:
    """Apply exactly one board gesture and return its ``tasks.restore`` undo.

    The strict wire shape (one gesture, required/forbidden fields) is validated
    by the Capability's input model; this repeats the invariants so a direct
    caller cannot produce a partial write.
    """
    task = await service.get_task(db, user_id, task_id)
    if task is None:
        raise LookupError(f"Task not found: {task_id}")

    if gesture == "place":
        if zone is None:
            raise ValueError("place requires a zone")
        if zone not in PLACE_ZONES:
            raise ValueError(f"Unknown board zone: {zone!r}")
        if color is not None:
            raise ValueError("place does not take a color")
        if on_date is not None:
            if zone != "this_week":
                raise ValueError("on_date is only for THIS WEEK placement")
            if not day < on_date <= day + timedelta(days=THIS_WEEK_DAYS):
                raise ValueError("on_date must be inside the board's next seven days")
        touched = set(_PLACE_FIELDS)
        if _place_writes_rank(zone, before_task_id, after_task_id):
            touched |= _PLACE_RANK_FIELD
        undo = snapshot_touched(task, frozenset(touched))
        await _place(
            db,
            task,
            day=day,
            zone=zone,
            before_task_id=before_task_id,
            after_task_id=after_task_id,
            on_date=on_date,
        )
    elif gesture == "color":
        if zone is not None or before_task_id is not None or after_task_id is not None:
            raise ValueError("color takes no zone or neighbours")
        if on_date is not None:
            raise ValueError("color takes no on_date")
        undo = snapshot_touched(task, frozenset({"note_color"}))
        await _color(db, task, color)
    elif gesture == "restore":
        if (
            zone is not None
            or before_task_id is not None
            or after_task_id is not None
            or color is not None
            or on_date is not None
        ):
            raise ValueError("restore takes no zone, neighbours, color or on_date")
        undo = snapshot_touched(task, frozenset({"status", "completed_at"}))
        await _restore(db, task)
    else:
        raise ValueError(f"Unknown board gesture: {gesture!r}")

    undo["task_id"] = task.id
    return BoardWriteResult(task=task, undo_params=undo)
