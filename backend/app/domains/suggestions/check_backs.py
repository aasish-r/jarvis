"""Due-promise check-backs: the bell form of a ``commitment_due`` signal (#183).

Ruling 20 retired the deterministic opener. A due promise now waits in the bell
as a ``coaching_check_back`` ``Suggestion`` and, when the user opens it, seeds a
conversation they started (the ``session-resolution`` pattern in
``conversations``). This module is the staging half: who is due, which one row
is raised, and the deterministic bookkeeping that stops the coach repeating
itself.

Four rules, all computed here and never chosen by the model:

- **Only due, open promises.** ``due_commitments`` excludes a resolved ref, so
  a task completed without the resolver hook still never raises.
- **At most one check-back waiting per user.** A second one on the same day
  would be the "two-bells" problem the design review called out; the first is
  the coach's one question.
- **One raise per cooldown, silence after two ignores.** The signal framework
  owns that state (``is_eligible``); a suppressed signal is skipped, not
  deleted, so a promise stays open and unresolved either way.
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
from app.domains.coaching.commitments import (
    commitment_due_signal,
    due_commitments,
    get_commitment,
)
from app.domains.coaching.delivery import DeliveryPlan, delivery_for
from app.domains.coaching.delivery_models import record_delivery_event
from app.domains.coaching.models import Commitment
from app.domains.coaching.reasons import CommitmentStatus
from app.domains.coaching.signals import COMMITMENT_DUE_SIGNAL_KIND
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion

logger = logging.getLogger(__name__)


def check_back_surface(plan: DeliveryPlan) -> str:
    """The bell form of a check-back: priority first, ordinary after an ignore.

    ``delivery_for`` demotes an ignored instant signal to the digest. A
    check-back has no digest home (#186 does not duplicate one), so the
    demotion costs it its priority instead of moving it: the promise still gets
    the second raise that "ignoring twice stops the raises" depends on.
    """
    return "priority_bell" if plan.is_priority_bell else "bell"


async def _check_back_waiting(db: AsyncSession, user_id: str, on: date) -> bool:
    """True while an unexpired check-back waits, i.e. today's raise already exists.

    Expiry is the commitment's own check-back date, so an unexpired pending row
    can only have been staged for today; tomorrow it is stale and the bell stops
    showing it without any cleanup write.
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

    Candidates are considered in ``(check_back_at, created_at)`` order — oldest
    promise first — and only the first eligible, deliverable one is raised.
    ``None`` means nothing new was staged: no open promise is due, one is
    already waiting, the coach was silenced for that promise, or the pending
    coaching cap is full.
    """
    on = today if today is not None else await user_today(db, user_id)
    if await _check_back_waiting(db, user_id, on):
        return None

    for commitment in await due_commitments(db, user_id, on):
        signal = commitment_due_signal(commitment)
        if not await coaching_service.is_eligible(db, user_id, signal):
            continue
        plan = await delivery_for(db, user_id, signal)
        suggestion = await coaching_suggestions.create_coaching_check_back(
            db,
            user_id,
            commitment,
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
            kind=COMMITMENT_DUE_SIGNAL_KIND,
            event="sent",
            ref_type="commitment",
            ref_id=commitment.id,
        )
        logger.info(
            "Check-back staged user=%s commitment=%s delivery=%s",
            user_id,
            commitment.id,
            suggestion.parsed_data.get("delivery"),
        )
        return suggestion
    return None


async def stage_due_check_backs_for_all_users(
    db: AsyncSession, *, today: date | None = None
) -> int:
    """Run the check-back staging for every user who may have a due promise.

    The scheduler calls this hourly. Each user is committed on its own so one
    bad row cannot roll back everyone else's raise (the job-swallowing style of
    ``core/scheduler.py``); the return value is the number of check-backs newly
    staged. With no ``today`` each user's own local day decides, so a single
    server date never buckets the run.
    """
    stmt = (
        select(Commitment.user_id)
        .where(Commitment.status == CommitmentStatus.open.value)
        .distinct()
    )
    if today is not None:
        # A caller-supplied day is one cohort; a live run resolves per user.
        stmt = stmt.where(Commitment.check_back_at <= today)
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
    """Defer a check-back one day without resolving the promise.

    The card disappears on both surfaces until the next local midnight and the
    commitment stays ``open``. A skip is not an ignore: it writes a ``skipped``
    delivery event (and no outcome), so the two-ignore silence is still earned
    only by actually dismissing the item. Returns the ISO instant the signal
    becomes eligible again.
    """
    parsed = suggestion.parsed_data or {}
    commitment = await get_commitment(db, user_id, str(parsed.get("commitment_id") or ""))
    if commitment is None:
        raise ValueError("That check-back has no promise to defer.")
    on = today if today is not None else await user_today(db, user_id)
    tomorrow = on + timedelta(days=1)
    until_utc, _ = await day_bounds(db, user_id, tomorrow)
    await coaching_service.suppress_signal(
        db, user_id, commitment_due_signal(commitment), until_utc
    )
    suggestion.status = "dismissed"
    suggestion.resolved_at = datetime.now(UTC)
    write_effect(EffectResource.suggestions)
    await record_delivery_event(
        db,
        user_id,
        kind=COMMITMENT_DUE_SIGNAL_KIND,
        event="skipped",
        ref_type="commitment",
        ref_id=commitment.id,
    )
    await db.flush()
    return until_utc.isoformat()


__all__ = [
    "check_back_surface",
    "skip_check_back",
    "stage_due_check_backs",
    "stage_due_check_backs_for_all_users",
]
