"""Lazy first-run staging at the bell seam (#180).

Ruling 15: the coach's first contact is one true observation, delivered as a
bell ``Suggestion``. This module composes the coaching detector with #179's
coaching-offer creator, so the observation is the same object the rest of the
bell already renders and its approve path already seeds a conversation.

The evaluation is idempotent and is called by the bell reads (web suggestions
list/count and the Conversation's device-token ``pending_suggestions``) **before**
ordinary coaching deliveries. No scheduler job and no write inside
``list_pending``: one-time state lives in the coaching signal-state row, and
nothing is written when there is no grounded observation.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.coaching import service as coaching_service
from app.domains.coaching.first_run import first_observation
from app.domains.coaching.models import CoachingSignalState
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion

logger = logging.getLogger(__name__)

# ``coaching_candidate`` was retired with the deterministic journal miner. A
# historical row still means the coach made contact, so it keeps first-run quiet.
_RETIRED_COACHING_TYPES: tuple[str, ...] = ("coaching_candidate",)


async def first_run_pending(db: AsyncSession, user_id: str) -> bool:
    """True until the coach has made any contact (raised signal or coaching item)."""
    raised = await db.scalar(
        select(CoachingSignalState.id)
        .where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.raised_count > 0,
        )
        .limit(1)
    )
    if raised is not None:
        return False

    coaching_item = await db.scalar(
        select(Suggestion.id)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.type.in_((*coaching_suggestions.COACHING_TYPES, *_RETIRED_COACHING_TYPES)),
        )
        .limit(1)
    )
    return coaching_item is None


async def ensure_first_observation(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> Suggestion | None:
    """Stage the first observation when the coach has never made contact.

    Returns the staged (or already staged) offer, else ``None`` — in which case
    nothing was written: not grounded, consent off, push level too low, or the
    coach has already introduced itself. The coaching signal-state row makes the
    contact one-shot; the Suggestion row is the user-visible audit and its
    approve seeds the observation into the conversation (#179).
    """
    if not await first_run_pending(db, user_id):
        return None

    signal = await first_observation(db, user_id, today=today)
    if signal is None:
        return None

    suggestion = await coaching_suggestions.create_coaching_offer(
        db,
        user_id,
        signal_kind=signal.kind,
        what=signal.statement,
        proposal=signal.question,
        body_text=f"{signal.statement} {signal.question}",
        today=today,
    )
    if suggestion is None:
        return None

    await coaching_service.record_signal_raised(db, user_id, signal)
    logger.info(
        "First observation staged user=%s suggestion=%s kind=%s",
        user_id,
        suggestion.id,
        signal.kind,
    )
    return suggestion


__all__ = ["ensure_first_observation", "first_run_pending"]
