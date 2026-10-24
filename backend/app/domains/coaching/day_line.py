"""The day line (#199): one quiet, deterministic sentence about today.

The Journal day header and the Android Today tab show a single line beside the
day it summarises — ``2 done · 1 dropped · free 15:00–17:00``. It is composed
**server-side** from facts the server already has (the day's items' own outcomes
and the timetable's free arithmetic) so both clients read the same sentence, with
the same labelled segments, and neither invents a second one. The web home idle
pane deliberately does not show it (#203); the idle Side Panel is an invitation,
not a status surface.

What it is not:

- **Not a signal.** It carries no question, no advice and no priority; it never
  raises or increments a coaching signal.
- **Not the digest.** The daily digest (#186) is a separate surface with its own
  items; this line only counts resolutions and names one free window, so the two
  cannot duplicate each other's copy.
- **Not a nag.** Nothing unresolved is named. At zero true statements the line
  is hidden entirely: :func:`day_line` returns ``None`` and the route answers the
  zero snapshot (``line`` null, ``segments`` empty, ``zero`` true).
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today as user_today
from app.domains.coaching.day_items import list_day_items
from app.domains.timetable.service import free_blocks

logger = logging.getLogger(__name__)

#: The line's only separator; surfaces render it verbatim.
SEPARATOR = " · "

#: The segment kinds, in render order. A drop is the item's own cancelled/skipped
#: state now (ADR-0035); there is no moved bucket.
DAY_LINE_KINDS: tuple[str, ...] = ("done", "dropped")


@dataclass(frozen=True, slots=True)
class DayLineSegment:
    """One labelled fragment; ``kind`` is its meaning, never its value.

    Native clients lay the line out from these segments, so ``kind`` names the
    fact (``done``/``dropped``/``free``) and ``text`` is the rendered fragment the
    server already wrote.
    """

    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class DayLine:
    """The composed sentence, its labelled segments, and whether the day has data."""

    text: str
    has_activity: bool
    segments: tuple[DayLineSegment, ...] = ()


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
        counts = Counter(item.status for item in items)
        segments: list[DayLineSegment] = []
        for kind in DAY_LINE_KINDS:
            if counts[kind]:
                segments.append(DayLineSegment(kind=kind, text=f"{counts[kind]} {kind}"))
        window = await _longest_free_window(db, user_id, day)
        if window is not None:
            segments.append(
                DayLineSegment(
                    kind="free",
                    text=(
                        f"free {window.starts_at.strftime('%H:%M')}"
                        f"–{window.ends_at.strftime('%H:%M')}"
                    ),
                )
            )
        if not segments:
            return None
        return DayLine(
            text=SEPARATOR.join(segment.text for segment in segments),
            has_activity=bool(items),
            segments=tuple(segments),
        )
    except Exception:
        logger.warning("Day line composition failed; hiding the line", exc_info=True)
        return None


__all__ = ["DAY_LINE_KINDS", "SEPARATOR", "DayLine", "DayLineSegment", "day_line"]
