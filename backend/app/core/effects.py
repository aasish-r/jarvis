"""Request-scoped data-effect collection.

A write declares the resources it dirtied as it writes, next to the domain
knowledge that knows what actually changed. The declaration is collected for
the lifetime of one request and surfaced to the client (typically as the
``X-Data-Effects`` response header) so the query cache can be reconciled without
every call site hand-writing invalidation.

Tokens are ``resource`` or ``resource:identity`` — e.g. ``"tasks"`` or
``"dayPlan:2026-09-16"``. The server never knows a query key; the client owns
the resource-to-key mapping.
"""

from __future__ import annotations

from contextvars import ContextVar

_effects: ContextVar[list[str] | None] = ContextVar("data_effects", default=None)


def begin_effects() -> None:
    """Start a fresh collection for the current request/task."""
    _effects.set([])


def emit_effect(resource: str, identity: str | None = None) -> None:
    """Declare that ``resource`` (optionally a specific ``identity``) is stale.

    Safe to call outside a request (e.g. direct service tests): a collector is
    created on demand and simply never drained.
    """
    token = f"{resource}:{identity}" if identity else resource
    bucket = _effects.get()
    if bucket is None:
        bucket = []
        _effects.set(bucket)
    if token not in bucket:
        bucket.append(token)


def current_effects() -> list[str]:
    """The tokens collected so far, without clearing them."""
    return list(_effects.get() or [])


def drain_effects() -> list[str]:
    """Return and clear the collected tokens."""
    bucket = _effects.get() or []
    _effects.set([])
    return list(bucket)
