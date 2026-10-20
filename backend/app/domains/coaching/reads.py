"""The declared tuple of per-domain signal reads — the framework's extension point.

This is deliberately not a registry. A domain that grows a detector appends one
function to ``SIGNAL_READS``; the framework runs the tuple in order and keeps
the deterministic selection rule in ``coaching/service.py``.

``timetable_gap_read`` is the first real member (#195): the declared-vs-inferred
sleep shape gap. It is a thin adapter over
``app.domains.timetable.signals.declared_vs_inferred_gap`` so the timetable
domain never imports coaching (the edge runs ``coaching -> timetable`` only).
Planned members, each landing with its own issue:

- due commitments — #176
- fresh journal observation — #181
- reason-mix / missed-by-weekday patterns — #178
- free blocks — #197
- sleep deviation — #198 (should reuse the timetable observation rather than
  register a second sleep-gap detector)

``CoachContext`` is the only input a read gets, so adding a domain never means
editing a prompt or a selection rule.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.timetable.signals import declared_vs_inferred_gap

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


SIGNAL_READS: tuple[SignalRead, ...] = (timetable_gap_read,)

__all__ = ["SIGNAL_READS", "SignalRead", "timetable_gap_read"]
