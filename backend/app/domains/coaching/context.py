"""The coaching context and the declared per-domain signal reads.

``CoachContext`` carries everything a read is allowed to depend on: the turn's
session, owner, user-local date and zone. It is built once per turn through the
ADR-0008 clock seam, never from a server clock.

The read tuple is the extension point (design record §12 I12): there is no
registry and no provider protocol. A domain that grows a detector appends one
``SignalRead`` to ``SIGNAL_READS`` in ``coaching/reads.py``; until then the
framework is exercised through injected reads in tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today as user_today
from app.core.time import user_tz


@dataclass(frozen=True, slots=True)
class CoachContext:
    """Per-turn inputs for a signal read: session, owner, local date and zone."""

    db: AsyncSession
    user_id: str
    today: date
    tz: ZoneInfo


async def coach_context(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> CoachContext:
    """Build the context once per turn; ``today`` limits a double clock read."""
    tz = await user_tz(db, user_id)
    if today is None:
        today = await user_today(db, user_id)
    return CoachContext(db=db, user_id=user_id, today=today, tz=tz)
