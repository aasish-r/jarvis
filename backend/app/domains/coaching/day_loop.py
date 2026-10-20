"""The day-loop detector (#182): yesterday is still open.

The auto-miss sweep silently flips unfinished blocks to ``missed``; nothing asks
the user what actually happened. This detector is the one question that turns
that guess into a resolution: *N things from yesterday are still open — do you
want to close the day?*

It is a **pattern-family** signal, stated with its real count (Ruling 3), fired
at most once for the day loop (`day_unclosed` carries no ref, so the framework's
one-signal-per-turn rule and the state row's cooldown give one ask per day). It
never names an item and never prescribes a reason: the count is the fact, the
closing is the user's.

Gates: the coach must be allowed to read the planner/calendar family (#171) and
the push level must permit reflection-class contact (#170) — level 1 means the
coach may not open the topic at all.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import PRIORITY_PATTERN, Signal
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.push import Initiation
from app.domains.settings.service import may_initiate, may_read

#: Wire-stable signal kind; also the state-row key (one row for the loop).
DAY_UNCLOSED_KIND = "day_unclosed"
#: The loop may ask once a day while yesterday stays open; not the 14-day
#: pattern cooldown, which is for observations that are not a daily nudge.
DAY_UNCLOSED_COOLDOWN = timedelta(days=1)
#: One open item is enough to ask; the sample size is the real count.
DAY_UNCLOSED_MINIMUM = 1

_QUESTION = "Do you want to close the day?"


def _statement(count: int) -> str:
    """State the count; the honesty of the loop is in the number (Ruling 3)."""
    if count == 1:
        return "1 thing from yesterday is still open."
    return f"{count} things from yesterday are still open."


async def unclosed_day_read(ctx: CoachContext) -> Sequence[Signal]:
    """At most one ``day_unclosed`` signal for yesterday's unresolved items.

    Consent and push gates come first so a switched-off family or a silent
    push level costs no database work beyond the settings read.
    """
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return ()
    if not await may_initiate(ctx.db, ctx.user_id, Initiation.REFLECTION):
        return ()

    # Imported here rather than at module scope: the dispositions service reads
    # the signal framework (for resolutions), so a module-level import would
    # close a cycle through ``service -> reads -> day_loop``.
    from app.domains.coaching.dispositions import unresolved_day_items

    yesterday = ctx.today - timedelta(days=1)
    items = await unresolved_day_items(ctx.db, ctx.user_id, yesterday)
    if not items:
        return ()
    return (
        Signal(
            kind=DAY_UNCLOSED_KIND,
            priority=PRIORITY_PATTERN,
            severity="info",
            sample_size=len(items),
            minimum=DAY_UNCLOSED_MINIMUM,
            statement=_statement(len(items)),
            question=_QUESTION,
            cooldown=DAY_UNCLOSED_COOLDOWN,
            due_at=ctx.today,
        ),
    )


__all__ = [
    "DAY_UNCLOSED_COOLDOWN",
    "DAY_UNCLOSED_KIND",
    "DAY_UNCLOSED_MINIMUM",
    "unclosed_day_read",
]
