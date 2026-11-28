"""The ``task_stale`` signal read (#222).

An open task that has been parked too long — unscheduled or carried for at least
14 days — or that the user has explicitly moved at least three times is one
observation worth raising on the board. The detector is a coaching read over the
tasks models (the edge runs coaching -> tasks only), so the tasks domain keeps
never importing coaching.

The statement carries the real trigger number and the question names the task by
title and asks one thing (it stands alone as a journal prompt, #549);
nothing here decides delivery, wording beyond this line, or whether the signal
wins the board's slot. That is ``coaching/service.py`` and ``coaching/board.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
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


def _quoted(task: Task) -> str:
    """The task's title in curly quotes, so a prompt names its subject (#549)."""
    title = " ".join((task.title or "").split()) or "This task"
    return f"\u201c{title}\u201d"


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
        question=f"{_quoted(task)} has waited {parked} days. Still want it?",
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
        question=f"{_quoted(task)} has moved {moves} times. Still worth keeping?",
        cooldown=COOLDOWN_TASK_STALE,
        ref_type="task",
        ref_id=task.id,
    )


#: Which of the two thresholds selected a stale card.
StaleTrigger = Literal["parked", "moved"]


@dataclass(frozen=True)
class StaleTask:
    """One task the stale rule catches, with the trigger that caught it.

    ``parked_days`` is 0 for a card whose trigger is the move count alone.
    ``trigger`` names which threshold selected it, so callers can word the
    reason honestly instead of inventing one.
    """

    task: Task
    parked_days: int
    trigger: StaleTrigger


async def stale_tasks(ctx: CoachContext) -> Sequence[StaleTask]:
    """Every open task parked >= 14 days or explicitly moved >= 3 times.

    Read-only and deterministic: parked days descending, then moves descending,
    then the task's own age and id, so a board surface picks the same card every
    time. Consent needs no family here: tasks are core coaching data, and the
    board is a surface the user opened.
    """
    result = await ctx.db.execute(
        select(Task).where(
            Task.user_id == ctx.user_id,
            Task.deleted_at.is_(None),
            Task.completed_at.is_(None),
            Task.status.not_in(_OPEN_EXCLUDED_STATUSES),
        )
    )
    stale: list[StaleTask] = []
    for task in result.scalars().all():
        parked = _parked_days(task, ctx.today, ctx.tz)
        if parked is not None and parked >= PARKED_MINIMUM_DAYS:
            stale.append(StaleTask(task=task, parked_days=parked, trigger="parked"))
        elif task.deferred_count >= MOVES_MINIMUM:
            stale.append(StaleTask(task=task, parked_days=parked or 0, trigger="moved"))
    stale.sort(
        key=lambda item: (
            -item.parked_days,
            -item.task.deferred_count,
            item.task.created_at or datetime.min,
            item.task.id,
        )
    )
    return stale


async def task_stale_read(ctx: CoachContext) -> Sequence[Signal]:
    """One signal per open task the stale rule catches.

    The wording stays here: ``StaleTask`` is the shared trigger read, and this
    adapter turns it into the framework's value type.
    """
    signals: list[Signal] = []
    for stale in await stale_tasks(ctx):
        if stale.trigger == "parked":
            signals.append(_stale_signal(stale.task, stale.parked_days))
        else:
            signals.append(_moved_signal(stale.task, stale.parked_days))
    return signals


__all__ = [
    "MOVES_MINIMUM",
    "PARKED_MINIMUM_DAYS",
    "StaleTask",
    "StaleTrigger",
    "TASK_STALE_SIGNAL_KIND",
    "stale_tasks",
    "task_stale_read",
]
