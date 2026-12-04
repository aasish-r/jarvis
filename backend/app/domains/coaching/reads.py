"""The declared tuple of per-domain signal reads — the framework's extension point.

This is deliberately not a registry. A domain that grows a detector appends one
function to ``SIGNAL_READS``; the framework runs the tuple in order and keeps
the deterministic selection rule in ``coaching/service.py``.

The registered members:

- ``timetable_gap_read`` (#195) — the declared-vs-inferred sleep shape gap. It
  is a thin adapter over ``app.domains.timetable.signals.declared_vs_inferred_gap``
  so the timetable domain never imports coaching (the edge runs
  ``coaching -> timetable`` only).
- ``read_missed_reason_mix`` (#178) — the dominant reason across the last
  classified misses, from planner session feedback; the detector lives in
  ``coaching/reasons.py`` and never uses a calendar window.
- ``free_block_read`` (#197) — an interval the declared timetable arithmetic says
  is free, on a day whose cached calendar is fresh.
- ``sleep_deviation_read`` (#198) — inferred nights versus the declared sleep
  window. The detector lives in the sleep domain; the declared windows are
  fetched here and injected because the timetable already reads sleep.
- ``task_stale_read`` (#222) — an open task parked >= 14 days or moved >= 3
  times; the board's coach observation. The detector lives in
  ``coaching/task_stale.py`` and reads the tasks models only.
- ``health_context_read`` (#187) — misses overlapping a recorded period or a
  short-sleep cluster, asked as one question and never applied silently; the
  detector lives in ``coaching/health_context.py``.
- ``focus_pattern_read`` (#557) — the focus patterns: clean blocks by time of
  day, the app that broke the most recent blocks, and the top pause theme, each
  with its sample size, a minimum and one proposed change. The detectors live in
  ``coaching/focus.py`` and read mental's focus facts (coaching reads mental,
  never the other way round).

Planned members, each landing with its own issue:

- fresh journal observation — #181

``CoachContext`` is the only input a read gets, so adding a domain never means
editing a prompt or a selection rule.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from app.domains.coaching.context import CoachContext
from app.domains.coaching.focus import focus_pattern_read
from app.domains.coaching.health_context import health_context_observation
from app.domains.coaching.reasons import read_missed_reason_mix
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.coaching.task_stale import task_stale_read
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read
from app.domains.sleep.signals import SLEEP_DEVIATION_KIND, sleep_deviation_observation
from app.domains.timetable.service import declared_sleep_windows
from app.domains.timetable.signals import (
    FREE_BLOCK_KIND,
    declared_vs_inferred_gap,
    free_block_offer,
)

SignalRead = Callable[[CoachContext], Awaitable[Sequence[Signal]]]


async def timetable_gap_read(ctx: CoachContext) -> Sequence[Signal]:
    """The declared-vs-inferred shape gap, as a pattern-priority signal.

    Returns nothing until the user has a declared sleep window and #194 has
    enough signal-eligible nights; the timetable detector owns the thresholds
    and never claims sleep without evidence.
    """
    observation = await declared_vs_inferred_gap(ctx.db, ctx.user_id)
    if observation is None:
        return ()
    return (
        Signal(
            kind=observation.kind,
            priority=PRIORITY_PATTERN,
            severity="info",
            sample_size=observation.sample_size,
            minimum=observation.minimum,
            statement=observation.statement,
            question=observation.question,
            cooldown=COOLDOWN_PATTERN,
        ),
    )


async def free_block_read(ctx: CoachContext) -> Sequence[Signal]:
    """A free interval the declared timetable promises today or tomorrow (#197).

    Consent: free blocks are calendar and timetable structure, so the read sits
    under ``calendar_timetable``. The detector is silent unless a day's cached
    calendar is fresh, and it only ever names an interval the declared arithmetic
    returned — never a gap inferred from the inferred layer.
    """
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return ()
    observation = await free_block_offer(ctx.db, ctx.user_id, today=ctx.today)
    if observation is None:
        return ()
    return (
        Signal(
            kind=FREE_BLOCK_KIND,
            priority=PRIORITY_PATTERN,
            severity="info",
            sample_size=observation.sample_size,
            minimum=observation.minimum,
            statement=observation.statement,
            question=observation.question,
            cooldown=COOLDOWN_PATTERN,
            due_at=observation.ref_date,
            ref_type="date",
            ref_id=observation.ref_date.isoformat(),
        ),
    )


async def sleep_deviation_read(ctx: CoachContext) -> Sequence[Signal]:
    """Inferred nights versus the declared sleep window (#198).

    Consent: sleep is ``activity_health`` (off by default), and the benchmark is
    the declared timetable, so both families must be on. The declared windows are
    fetched here and passed into the sleep detector so the sleep domain never has
    to import the timetable domain (the timetable already reads sleep).
    """
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.ACTIVITY_HEALTH):
        return ()
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return ()
    declared = await declared_sleep_windows(ctx.db, ctx.user_id)
    observation = await sleep_deviation_observation(
        ctx.db, ctx.user_id, today=ctx.today, declared=declared
    )
    if observation is None:
        return ()
    return (
        Signal(
            kind=SLEEP_DEVIATION_KIND,
            priority=PRIORITY_PATTERN,
            severity="info",
            sample_size=observation.sample_size,
            minimum=observation.minimum,
            statement=observation.statement,
            question=observation.question,
            cooldown=COOLDOWN_PATTERN,
        ),
    )


async def health_context_read(ctx: CoachContext) -> Sequence[Signal]:
    """Misses overlapping a recorded period or a short-sleep cluster (#187).

    Consent lives in the detector: it returns ``None`` without both
    ``activity_health`` and ``cycle`` (and the planner family the misses come
    from), *before* any health or sleep query runs. The observation is always a
    question — Ruling 17 forbids acting on this context silently — so this
    adapter has no plan-changing side to it.
    """
    observation = await health_context_observation(ctx.db, ctx.user_id, today=ctx.today)
    return () if observation is None else (observation,)


SIGNAL_READS: tuple[SignalRead, ...] = (
    timetable_gap_read,
    read_missed_reason_mix,
    free_block_read,
    sleep_deviation_read,
    health_context_read,
    task_stale_read,
    focus_pattern_read,
)

__all__ = [
    "SIGNAL_READS",
    "SignalRead",
    "focus_pattern_read",
    "free_block_read",
    "health_context_read",
    "task_stale_read",
    "sleep_deviation_read",
    "timetable_gap_read",
]
