"""The declared tuple of per-domain signal reads — the framework's extension point.

This is deliberately not a registry. A domain that grows a detector appends one
function to ``SIGNAL_READS``; the framework runs the tuple in order and keeps
the deterministic selection rule in ``coaching/service.py``. The tuple is empty
in this issue (wave 1, #173 — framework only, no user-visible output); the
planned members are:

- due commitments — #176
- fresh journal observation — #181
- reason-mix / missed-by-weekday patterns — #178
- free blocks — #197
- sleep deviation — #198

``CoachContext`` is the only input a read gets, so adding a domain never means
editing a prompt or a selection rule.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import Signal

SignalRead = Callable[[CoachContext], Awaitable[Sequence[Signal]]]

SIGNAL_READS: tuple[SignalRead, ...] = ()

__all__ = ["SIGNAL_READS", "SignalRead"]
