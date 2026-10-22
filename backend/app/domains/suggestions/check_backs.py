"""Overdue-task check-backs: the bell form of a ``task_overdue`` signal (#183).

Ruling 20 retired the deterministic opener. An overdue task now waits in the
bell as a ``coaching_check_back`` ``Suggestion`` and, when the user opens it,
seeds a conversation they started (the ``session-resolution`` pattern in
``conversations``). This module is the staging half: who is overdue, which one
row is raised, and the deterministic bookkeeping that stops the coach repeating
itself.

Four rules, all computed here and never chosen by the model:

- **Only open, overdue tasks.** A task whose ``due_date`` is before the user's
  local today and whose status is still open is eligible; the coach asks the day
  after the task was due, not on the due date.
- **At most one check-back waiting per user.** A second one on the same day
  would be the "two-bells" problem the design review called out; the first is
  the coach's one question.
- **One raise per cooldown, silence after two ignores.** The signal framework
  owns that state (``is_eligible``); a suppressed signal is skipped, not
  deleted, so the task stays open either way.
- **The bell is the only home.** A check-back is never a push and never a digest
  line: the instant tier is bell-only this wave, and after an ignore the item
  keeps its place but loses priority rather than moving to a digest that would
  duplicate it.

Staging writes no ``Notification`` and appends no message: the conversation
starts only when the user opens the item.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds
from app.core.time import today as user_today
from app.domains.coaching import service as coaching_service
from app.domains.coaching.delivery import DeliveryPlan, delivery_for
from app.domains.coaching.delivery_models import record_delivery_event
from app.domains.coaching.signals import (
    COOLDOWN_DUE_TASK,
    PRIORITY_DUE_TASK,
    TASK_OVERDUE_SIGNAL_KIND,
    Signal,
)
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task
from app.domains.tasks.service import get_task

logger = logging.getLogger(__name__)


def task_overdue_signal(task: Task) -> Signal:
    """The ``task_overdue`` signal for one open task.

    Built from the row rather than a detector read because the task *is* the
    fact: the due date is the overdue date, and the sample is one task (Ruling 3
    — a count you can state). The identity is the task id, so raising, ignoring
    and answering all land on one signal-state row.
    """
    return Signal(
        kind=TASK_OVERDUE_SIGNAL_KIND,
        priority=PRIORITY_DUE_TASK,
        severity="info",
        sample_size=1,
        minimum=1,
        statement=task.title,
        question="How did it go?",
        cooldown=COOLDOWN_DUE_TASK,
        due_at=task.due_date,
        ref_type="task",
        ref_id=task.id,
    )


def check_back_surface(plan: DeliveryPlan) -> str:
    """The bell form of a check-back: priority first, ordinary after an ignore.

    ``delivery_for`` demotes an ignored instant signal to the digest. A
    check-back has no digest home (#186 does not duplicate one), so the
    demotion costs it its priority instead of moving it: the task still gets
    the second raise that "ignoring twice stops the raises" depends on.
    """
    return "priority_bell" if plan.is_priority_bell else "bell"


def _overdue_query(user_id: str, on: date):
    return (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.due_date.is_not(None),
            Task.due_date < on,
            Task.status.not_in(coaching_suggestions.CHECK_BACK_EXCLUDED_TASK_STATUSES),
        )
        .order_by(Task.due_date.asc(), Task.created_at.asc())
    )


async def _check_back_waiting(db: AsyncSession, user_id: str, on: date) -> bool:
    """True while an unexpired check-back waits, i.e. today's raise already exists.

    Expiry is the day the item was raised, so an unexpired pending row can only
    have been staged for today; tomorrow it is stale and the bell stops showing
    it without any cleanup write.
    """
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.status == "pending",
            Suggestion.type == coaching_suggestions.COACHING_CHECK_BACK,
        )
    )
    return any(
        not coaching_suggestions.is_expired(suggestion, on) for suggestion in result.scalars().all()
    )


async def stage_due_check_backs(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> Suggestion | None:
    """Stage the user's one check-back for the local day, or ``None``.

    Candidates are considered in ``(due_date, created_at)`` order — the task
    that has been overdue longest first — and only the first eligible,
    deliverable one is raised. ``None`` means nothing new was staged: no open
    task is overdue, one is already waiting, the coach was silenced for that
    task, or the pending coaching cap is full.
    """
    on = today if today is not None else await user_today(db, user_id)
    if await _check_back_waiting(db, user_id, on):
        return None

    for task in (await db.execute(_overdue_query(user_id, on))).scalars().all():
        signal = task_overdue_signal(task)
        if not await coaching_service.is_eligible(db, user_id, signal):
            continue
        plan = await delivery_for(db, user_id, signal)
        suggestion = await coaching_suggestions.create_coaching_check_back(
            db,
            user_id,
            task,
            today=on,
            delivery=check_back_surface(plan),
        )
        if suggestion is None:
            # The cap is global, so the remaining candidates cannot fit either.
            return None
        await coaching_service.record_signal_raised(db, user_id, signal)
        await record_delivery_event(
            db,
            user_id,
            kind=TASK_OVERDUE_SIGNAL_KIND,
            event="sent",
            ref_type="task",
            ref_id=task.id,
        )
        logger.info(
            "Check-back staged user=%s task=%s delivery=%s",
            user_id,
            task.id,
            suggestion.parsed_data.get("delivery"),
        )
        return suggestion
    return None


async def stage_due_check_backs_for_all_users(
    db: AsyncSession, *, today: date | None = None
) -> int:
    """Run the check-back staging for every user with an overdue task.

    The scheduler calls this hourly. Each user is committed on its own so one
    bad row cannot roll back everyone else's raise (the job-swallowing style of
    ``core/scheduler.py``); the return value is the number of check-backs newly
    staged. With no ``today`` each user's own local day decides, so a single
    server date never buckets the run.
    """
    stmt = (
        select(Task.user_id)
        .where(
            Task.deleted_at.is_(None),
            Task.due_date.is_not(None),
            Task.status.not_in(coaching_suggestions.CHECK_BACK_EXCLUDED_TASK_STATUSES),
        )
        .distinct()
    )
    if today is not None:
        # A caller-supplied day is one cohort; a live run resolves per user.
        stmt = stmt.where(Task.due_date < today)
    user_ids = list((await db.execute(stmt)).scalars().all())

    staged = 0
    for user_id in user_ids:
        try:
            if await stage_due_check_backs(db, user_id, today=today) is not None:
                staged += 1
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("Check-back staging failed user=%s", user_id)
    return staged


async def skip_check_back(
    db: AsyncSession,
    user_id: str,
    suggestion: Suggestion,
    *,
    today: date | None = None,
) -> str:
    """Snooze a check-back one day without touching the task.

    The card disappears on both surfaces until the next local midnight and the
    task stays open. A skip is not an ignore: it writes a ``skipped`` delivery
    event (and no outcome), so the two-ignore silence is still earned only by
    actually dismissing the item. Returns the ISO instant the signal becomes
    eligible again.
    """
    parsed = suggestion.parsed_data or {}
    task = await get_task(db, user_id, str(parsed.get("task_id") or ""))
    if task is None:
        raise ValueError("That check-back has no task to defer.")
    on = today if today is not None else await user_today(db, user_id)
    tomorrow = on + timedelta(days=1)
    until_utc, _ = await day_bounds(db, user_id, tomorrow)
    await coaching_service.suppress_signal(db, user_id, task_overdue_signal(task), until_utc)
    suggestion.status = "dismissed"
    suggestion.resolved_at = datetime.now(UTC)
    write_effect(EffectResource.suggestions)
    await record_delivery_event(
        db,
        user_id,
        kind=TASK_OVERDUE_SIGNAL_KIND,
        event="skipped",
        ref_type="task",
        ref_id=task.id,
    )
    await db.flush()
    return until_utc.isoformat()


__all__ = [
    "check_back_surface",
    "skip_check_back",
    "stage_due_check_backs",
    "stage_due_check_backs_for_all_users",
    "task_overdue_signal",
]
