"""The day line (#199): one quiet, deterministic sentence about today.

The Journal day header and the Android Today tab show a single line beside the
day it summarises — ``2 done · 1 moved · free 15:00–17:00``. It is composed
**server-side** from facts the server already has (the day's resolved items and
the timetable's free arithmetic) so both clients read the same sentence, with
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
class DayLineSegment:
    """One labelled fragment; ``kind`` is its meaning, never its value.

    Native clients lay the line out from these segments, so ``kind`` names the
    fact (``done``/``moved``/``dropped``/``free``) and ``text`` is the rendered
    fragment the server already wrote.
    """

    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class DayLine:
    """The composed sentence, its labelled segments, and whether the day has data."""

    text: str
    has_activity: bool
    segments: tuple[DayLineSegment, ...] = ()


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
        segments: list[DayLineSegment] = []
        for kind in DISPOSITION_STATUSES:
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
            has_activity=bool(items or counts),
            segments=tuple(segments),
        )
    except Exception:
        logger.warning("Day line composition failed; hiding the line", exc_info=True)
        return None


__all__ = ["SEPARATOR", "DayLine", "DayLineSegment", "day_line"]
