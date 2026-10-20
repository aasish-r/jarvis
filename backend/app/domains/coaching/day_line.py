"""The day line (#199): one quiet, deterministic sentence about today.

The web shell (and later the Android Today tab) shows a single line above the
plan — ``2 done · 1 moved · free 15:00–17:00``. It is composed **server-side**
from facts the server already has (today's resolved items and the timetable's
free arithmetic) so both clients read the same sentence and neither invents a
second one.

What it is not:

- **Not a signal.** It carries no question, no advice and no priority; it never
  raises or increments a coaching signal.
- **Not the digest.** The daily digest (#186) is a separate surface with its own
  items; this line only counts resolutions and names one free window, so the two
  cannot duplicate each other's copy.
- **Not a nag.** Nothing unresolved is named. At zero true statements the line
  is hidden entirely: :func:`day_line` returns ``None`` and the route answers
  ``{"line": null}``.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.core.time import today as user_today
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.dispositions import DISPOSITION_STATUSES, list_day_items
from app.domains.timetable.service import free_blocks

logger = logging.getLogger(__name__)

#: The line's only separator; surfaces render it verbatim.
SEPARATOR = " · "


@dataclass(frozen=True, slots=True)
class DayLine:
    """The composed sentence plus whether the day has any recorded data."""

    text: str
    has_activity: bool


async def _resolved_refs(
    db: AsyncSession, user_id: str, day: date, items
) -> dict[tuple[str, str], str]:
    """Every outcome that belongs to ``day``, keyed by the ref it resolved.

    Two sources are merged because both are true: the day's own items (a block
    completed in the planner counts even without a disposition) and the
    dispositions closed on this local day (a dropped block leaves the planner's
    day list when it is cancelled, but the drop still happened today).
    """
    outcomes: dict[tuple[str, str], str] = {}
    for item in items:
        if item.disposition is not None:
            outcome = item.disposition.status
        elif item.status in DISPOSITION_STATUSES:
            outcome = item.status
        elif item.status == "kept":
            # A kept promise is a done item, even though its own status word is
            # `kept` (commitments never say "done").
            outcome = "done"
        else:
            outcome = None
        if outcome is not None:
            outcomes[(item.ref_type, item.ref_id)] = outcome

    start, end = await day_bounds(db, user_id, day)
    rows = await db.execute(
        select(
            CoachingDisposition.ref_type, CoachingDisposition.ref_id, CoachingDisposition.status
        ).where(
            CoachingDisposition.user_id == user_id,
            CoachingDisposition.resolved_at >= start.astimezone(UTC).replace(tzinfo=None),
            CoachingDisposition.resolved_at < end.astimezone(UTC).replace(tzinfo=None),
        )
    )
    for ref_type, ref_id, status in rows.all():
        outcomes[(ref_type, ref_id)] = status
    return outcomes


async def _longest_free_window(db: AsyncSession, user_id: str, day: date):
    """The day's largest free interval, or ``None`` when the timetable is quiet.

    The timetable already refuses to answer when the calendar is not fresh, so
    an unknown day simply contributes nothing. The largest window is chosen over
    the first: it is the one worth naming, and "first" would need a clock.
    """
    result = await free_blocks(db, user_id, day, days=1)
    if not result.days:
        return None
    free = result.days[0].free
    if not free:
        return None
    return max(free, key=lambda block: block.minutes)


async def day_line(db: AsyncSession, user_id: str, *, today: date | None = None) -> DayLine | None:
    """Compose today's quiet line, or ``None`` when there is nothing true to say.

    Errors are swallowed: this is a cosmetic surface, and a broken calendar read
    must not break the page it decorates.
    """
    try:
        day = today if today is not None else await user_today(db, user_id)
        items = await list_day_items(db, user_id, day)
        counts = Counter((await _resolved_refs(db, user_id, day, items)).values())
        parts: list[str] = []
        if counts["done"]:
            parts.append(f"{counts['done']} done")
        if counts["moved"]:
            parts.append(f"{counts['moved']} moved")
        if counts["dropped"]:
            parts.append(f"{counts['dropped']} dropped")
        window = await _longest_free_window(db, user_id, day)
        if window is not None:
            parts.append(
                f"free {window.starts_at.strftime('%H:%M')}–{window.ends_at.strftime('%H:%M')}"
            )
        if not parts:
            return None
        return DayLine(text=SEPARATOR.join(parts), has_activity=bool(items or counts))
    except Exception:
        logger.warning("Day line composition failed; hiding the line", exc_info=True)
        return None


__all__ = ["SEPARATOR", "DayLine", "day_line"]
