"""First observation detector (#180): the coach's first contact is a true observation.

Ruling 15: no onboarding screen. The coach introduces itself by noticing
something true about data already in the system. The v1 detector is planner plan
fidelity over the **seven completed user-local days** — the design record's own
example ("you planned three deep-work blocks last week and finished none of them
after 14:00 — want to look?"). Since ADR-0035 a block that did not happen is
*cancelled*, not a stored miss, so the detector reads the item's own outcome.

This module owns the detector only: gates, grounded threshold, wording and
evidence. Staging the observation as a bell ``Suggestion`` lives in the
suggestions domain (``suggestions/first_run.py``) because that domain owns
``Suggestion`` rows and already imports coaching; the edge stays one-way, so
``coaching`` remains a leaf and the domain import graph acyclic.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local, user_tz
from app.core.time import today as user_today
from app.domains.coaching.signals import PRIORITY_PATTERN, Signal
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.push import Initiation, allows_initiation
from app.domains.settings.service import get_push_level, may_read

#: Wire-stable signal kind; also the one-time state-row key.
FIRST_OBSERVATION_KIND = "first_observation"
#: Grounded minimum: the Ruling 15 example's "three deep-work blocks".
FIRST_OBSERVATION_MIN_BLOCKS = 3
#: The seven completed local days before today (today itself is still in flight).
FIRST_OBSERVATION_WINDOW_DAYS = 7
#: Local hour after which a cancellation is worth naming as a time-of-day pattern.
DROPPED_AFTER_HOUR = 14
#: One-shot by the delivery gate; a very long cooldown is belt-and-braces.
FIRST_OBSERVATION_COOLDOWN = timedelta(days=3650)

_GROUNDED_STATUSES = ("done", "cancelled")
_COUNTED_BLOCK_TYPES = ("focus", "task")

_SOFT_QUESTION = "Is that still the week you want?"
_DIRECT_QUESTION = "Want to look at what got in the way?"


def _plural(count: int, singular: str) -> str:
    return singular if count == 1 else f"{singular}s"


def _was(count: int) -> str:
    return "was" if count == 1 else "were"


def _statement(finished: int, done: int, dropped: int, after_14: int) -> str:
    """The evidence-bearing observation; deterministic, no LLM wording."""
    statement = (
        f"You planned {finished} focus and task {_plural(finished, 'block')} in the last "
        f"{FIRST_OBSERVATION_WINDOW_DAYS} days: {done} {_was(done)} finished and "
        f"{dropped} {_was(dropped)} cancelled."
    )
    if after_14 >= 2:
        statement += (
            f" {after_14} of the {dropped} cancellations started after {DROPPED_AFTER_HOUR:02d}:00."
        )
    return statement


def _question(push_level: int) -> str:
    """Directness follows the push level (#170) without changing the evidence."""
    return _SOFT_QUESTION if push_level <= 2 else _DIRECT_QUESTION


async def _window(
    db: AsyncSession, user_id: str, today: date
) -> tuple[ZoneInfo, datetime, datetime]:
    """The UTC bounds of the seven completed local days before ``today``."""
    tz = await user_tz(db, user_id)
    start_date = today - timedelta(days=FIRST_OBSERVATION_WINDOW_DAYS)
    start = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)
    end = datetime.combine(today, time.min, tzinfo=tz).astimezone(UTC)
    return tz, start, end


async def first_observation(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> Signal | None:
    """One grounded observation about planner history, or ``None`` (stay silent).

    Gates: the user must consent to the coach reading ``calendar_timetable``
    (#171) and the push level must allow unbidden initiation (#170). Zero data,
    below-threshold data, weeks with nothing cancelled and detector failures all
    stay silent.
    """
    if not await may_read(db, user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return None

    push_level = await get_push_level(db, user_id)
    if not allows_initiation(push_level, Initiation.REFLECTION):
        return None

    on = today if today is not None else await user_today(db, user_id)
    tz, start, end = await _window(db, user_id, on)
    rows = (
        await db.execute(
            select(TimeBlock.starts_at, TimeBlock.status).where(
                TimeBlock.user_id == user_id,
                TimeBlock.block_type.in_(_COUNTED_BLOCK_TYPES),
                TimeBlock.status.in_(_GROUNDED_STATUSES),
                TimeBlock.starts_at >= start,
                TimeBlock.starts_at < end,
            )
        )
    ).all()

    finished = len(rows)
    if finished < FIRST_OBSERVATION_MIN_BLOCKS:
        return None

    dropped_rows = [row for row in rows if row.status == "cancelled"]
    if not dropped_rows:
        return None

    after_14 = sum(
        1 for row in dropped_rows if to_local(row.starts_at, tz).hour >= DROPPED_AFTER_HOUR
    )
    done = finished - len(dropped_rows)
    return Signal(
        kind=FIRST_OBSERVATION_KIND,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=finished,
        minimum=FIRST_OBSERVATION_MIN_BLOCKS,
        statement=_statement(finished, done, len(dropped_rows), after_14),
        question=_question(push_level),
        cooldown=FIRST_OBSERVATION_COOLDOWN,
    )


__all__ = [
    "FIRST_OBSERVATION_COOLDOWN",
    "FIRST_OBSERVATION_KIND",
    "FIRST_OBSERVATION_MIN_BLOCKS",
    "DROPPED_AFTER_HOUR",
    "FIRST_OBSERVATION_WINDOW_DAYS",
    "first_observation",
]
