"""Request-scoped data-effect collection.

A write declares the resources it dirtied as it writes, next to the domain
knowledge that knows what actually changed. The declaration is collected for
the lifetime of one request and surfaced to the client (typically as the
``X-Data-Effects`` response header) so the query cache can be reconciled without
every call site hand-writing invalidation.

Tokens are ``resource`` or ``resource:identity`` — e.g. ``"tasks"`` or
``"dayPlan:2026-09-16"``. The server never knows a query key; the client owns
the resource-to-key mapping. The closed set of resources is ``EffectResource``
(ADR-0007); ``write_effect`` is the preferred service-layer seam.
"""

from __future__ import annotations

import enum
from contextvars import ContextVar


class EffectResource(enum.StrEnum):
    """A resource a write can declare stale.

    The values are the wire tokens: ``resource`` on its own, or the
    ``resource`` half of a ``resource:identity`` token. ``comments``,
    ``events``, ``profiles`` and ``sleep`` were added by the Phase 1 sweep
    (ADR-0007 amendment) for writes that previously declared nothing;
    ``coaching`` was added with the coaching signal framework (#173).
    """

    comments = "comments"
    coaching = "coaching"
    day_plan = "dayPlan"
    events = "events"
    fitness = "fitness"
    gcal = "gcal"
    goals = "goals"
    guidelines = "guidelines"
    health = "health"
    notes = "notes"
    journal = "journal"
    learnings = "learnings"
    limitations = "limitations"
    memory = "memory"
    mental = "mental"
    momentum = "momentum"
    notifications = "notifications"
    profiles = "profiles"
    progress = "progress"
    settings = "settings"
    sleep = "sleep"
    suggestions = "suggestions"
    tasks = "tasks"
    timetable = "timetable"
    wellbeing = "wellbeing"


_effects: ContextVar[list[str] | None] = ContextVar("data_effects", default=None)


def begin_effects() -> None:
    """Start a fresh collection for the current request/task."""
    _effects.set([])


def emit_effect(resource: EffectResource | str, identity: str | None = None) -> None:
    """Declare that ``resource`` (optionally a specific ``identity``) is stale.

    Raw strings remain accepted at runtime so call sites migrate to
    ``EffectResource`` at their own pace (the Phase 1 sweep); new code should
    call ``write_effect`` instead.

    Safe to call outside a request (e.g. direct service tests): a collector is
    created on demand and simply never drained.
    """
    token = f"{resource}:{identity}" if identity else str(resource)
    bucket = _effects.get()
    if bucket is None:
        bucket = []
        _effects.set(bucket)
    if token not in bucket:
        bucket.append(token)


def write_effect(resource: EffectResource, identity: str | None = None) -> None:
    """Preferred service-layer seam: declare ``resource`` stale after a write."""
    emit_effect(resource, identity)


def current_effects() -> list[str]:
    """The tokens collected so far, without clearing them."""
    return list(_effects.get() or [])


def drain_effects() -> list[str]:
    """Return and clear the collected tokens."""
    bucket = _effects.get() or []
    _effects.set([])
    return list(bucket)
