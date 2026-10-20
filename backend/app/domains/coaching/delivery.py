"""Deterministic delivery policy for coaching signals (#177).

Ruling 20: the coach's agenda never interrupts a conversation. Every ``Signal``
is parked in one of three surfaces, decided by a **computed** tier — never by
the model:

- ``instant`` — rare and allowlisted by signal kind; v1 maps it to a **priority
  bell item** (bell-only directive, 2026-10-20: no push in this wave).
- ``digest`` — the default; batched into the daily summary.
- ``quiet`` — reached by decay from ``digest``; bell only.

The tier is derived, not stored. "Decay with silence" reads the signal's own
existing ``CoachingSignalState.last_outcome`` row: silence demotes one step and
nothing ever promotes. Two consecutive ignores are already handled by the
framework's ``suppressed_until``, so a suppressed signal never reaches delivery.

No surface is the conversation: the retired "before that —" opener has no API to
attach to here, and :func:`may_prepend_to_reply` is the named seam that says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.signals import Signal


class DeliveryTier(StrEnum):
    """How urgently a signal should reach the user."""

    INSTANT = "instant"
    DIGEST = "digest"
    QUIET = "quiet"


class DeliverySurface(StrEnum):
    """Where a signal waits. There is deliberately no conversation/turn member."""

    PRIORITY_BELL = "priority_bell"
    DIGEST = "digest"
    BELL = "bell"


#: Signals that may ask for the instant tier, by kind. Closed on purpose: a new
#: instant kind is a policy change, not a model or detector decision.
INSTANT_ALLOWLIST: frozenset[str] = frozenset({"commitment_due", "schedule_collision", "safety"})

DEFAULT_TIER = DeliveryTier.DIGEST

_SURFACE_FOR_TIER: dict[DeliveryTier, DeliverySurface] = {
    DeliveryTier.INSTANT: DeliverySurface.PRIORITY_BELL,
    DeliveryTier.DIGEST: DeliverySurface.DIGEST,
    DeliveryTier.QUIET: DeliverySurface.BELL,
}

# Demotion ladder for "decay with silence": ignored once, used less. Never upward.
_DEMOTED: dict[DeliveryTier, DeliveryTier] = {
    DeliveryTier.INSTANT: DeliveryTier.DIGEST,
    DeliveryTier.DIGEST: DeliveryTier.QUIET,
    DeliveryTier.QUIET: DeliveryTier.QUIET,
}


@dataclass(frozen=True, slots=True)
class DeliveryPlan:
    """A computed tier plus the surface it waits on."""

    tier: DeliveryTier
    surface: DeliverySurface

    @property
    def pushes(self) -> bool:
        """Bell-only directive: no delivery tier pushes in this wave."""
        return False

    @property
    def is_priority_bell(self) -> bool:
        """True when this plan is the instant tier's priority bell item."""
        return self.surface is DeliverySurface.PRIORITY_BELL


def may_prepend_to_reply() -> bool:
    """Ruling 20: a turn answers what was asked; the coach's agenda never prefixes it."""
    return False


def tier_for_kind(kind: str) -> DeliveryTier:
    """The nominal tier for a signal kind; every non-allowlisted kind is digest."""
    return DeliveryTier.INSTANT if kind in INSTANT_ALLOWLIST else DEFAULT_TIER


def _was_ignored(state: CoachingSignalState | None) -> bool:
    return state is not None and state.last_outcome == "ignored"


def compute_delivery(signal: Signal, state: CoachingSignalState | None = None) -> DeliveryPlan:
    """Compute the delivery plan for a signal, demoting it once if it was ignored.

    There is no tier argument and no model input: the signal's kind and its own
    recorded outcome are the only inputs. Silence demotes; nothing promotes.
    """
    tier = tier_for_kind(signal.kind)
    if _was_ignored(state):
        tier = _DEMOTED[tier]
    return DeliveryPlan(tier=tier, surface=_SURFACE_FOR_TIER[tier])


def _state_key(signal: Signal) -> tuple[str, str, str]:
    return (signal.kind, signal.ref_type or "", signal.ref_id or "")


async def delivery_for(db: AsyncSession, user_id: str, signal: Signal) -> DeliveryPlan:
    """Load the signal's outcome history and compute its plan (read-only)."""
    kind, ref_type, ref_id = _state_key(signal)
    state = await db.scalar(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == kind,
            CoachingSignalState.ref_type == ref_type,
            CoachingSignalState.ref_id == ref_id,
        )
    )
    return compute_delivery(signal, state)


__all__ = [
    "DEFAULT_TIER",
    "INSTANT_ALLOWLIST",
    "DeliveryPlan",
    "DeliverySurface",
    "DeliveryTier",
    "compute_delivery",
    "delivery_for",
    "may_prepend_to_reply",
    "tier_for_kind",
]
