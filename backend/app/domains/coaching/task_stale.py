"""The ``task_stale`` signal read (#222).

An open task that has been parked too long — unscheduled or carried for at least
14 days — or that the user has explicitly moved at least three times is one
observation worth raising on the board. The detector is a coaching read over the
tasks models (the edge runs coaching -> tasks only), so the tasks domain keeps
never importing coaching.

The statement carries the real trigger number and the question asks one thing;
nothing here decides delivery, wording beyond this line, or whether the signal
wins the board's slot. That is ``coaching/service.py`` and ``coaching/board.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.time import to_local
from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import (
    COOLDOWN_TASK_STALE,
    PRIORITY_TASK_STALE,
    Signal,
)
from app.domains.tasks.models import Task

TASK_STALE_SIGNAL_KIND = "task_stale"
PARKED_MINIMUM_DAYS = 14
MOVES_MINIMUM = 3

_OPEN_EXCLUDED_STATUSES = ("done", "skipped")


def _parked_days(task: Task, today: date, tz: ZoneInfo) -> int | None:
    """Days the card has been waiting, or None when it is not parked.

    A future/today-scheduled card is not parked; a carried card counts from its
    scheduled day; an unscheduled card counts from the day it landed.
    """
    if task.scheduled_date is not None:
        if task.scheduled_date >= today:
            return None
        return (today - task.scheduled_date).days
    if task.created_at is None:
        return None
    return max(0, (today - to_local(task.created_at, tz).date()).days)


def _stale_signal(task: Task, parked: int) -> Signal:
    moves = task.deferred_count
    if moves > 0:
        statement = f"Parked {parked} days and moved {moves}×."
    else:
        statement = f"Parked {parked} days."
    return Signal(
        kind=TASK_STALE_SIGNAL_KIND,
        priority=PRIORITY_TASK_STALE,
        severity="info",
        sample_size=parked,
        minimum=PARKED_MINIMUM_DAYS,
        statement=statement,
        question="Still the day you want for it, or is it time to let it go?",
        cooldown=COOLDOWN_TASK_STALE,
        ref_type="task",
        ref_id=task.id,
    )


def _moved_signal(task: Task, parked: int) -> Signal:
    moves = task.deferred_count
    statement = f"Moved {moves}× since it landed"
    if parked:
        statement += f", {parked} days ago."
    else:
        statement += "."
    return Signal(
        kind=TASK_STALE_SIGNAL_KIND,
        priority=PRIORITY_TASK_STALE,
        severity="info",
        sample_size=moves,
        minimum=MOVES_MINIMUM,
        statement=statement,
        question="Is it still worth keeping on the board?",
        cooldown=COOLDOWN_TASK_STALE,
        ref_type="task",
        ref_id=task.id,
    )


async def task_stale_read(ctx: CoachContext) -> Sequence[Signal]:
    """One signal per open task parked >= 14 days or explicitly moved >= 3 times.

    Read-only. Consent needs no family here: tasks are core coaching data, and
    the board is a surface the user opened.
    """
    result = await ctx.db.execute(
        select(Task).where(
            Task.user_id == ctx.user_id,
            Task.deleted_at.is_(None),
            Task.completed_at.is_(None),
            Task.status.not_in(_OPEN_EXCLUDED_STATUSES),
        )
    )
    signals: list[Signal] = []
    for task in result.scalars().all():
        parked = _parked_days(task, ctx.today, ctx.tz)
        if parked is not None and parked >= PARKED_MINIMUM_DAYS:
            signals.append(_stale_signal(task, parked))
        elif task.deferred_count >= MOVES_MINIMUM:
            signals.append(_moved_signal(task, parked or 0))
    return signals


__all__ = [
    "MOVES_MINIMUM",
    "PARKED_MINIMUM_DAYS",
    "TASK_STALE_SIGNAL_KIND",
    "task_stale_read",
]
