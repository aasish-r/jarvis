"""The commitment status and reason vocabulary.

The eight reasons are the closed set from design record §5.11: a reason is not a
label, it selects the intervention. ``LEGACY_MISSED_REASON_MAP`` is the one
boundary where the five reasons already collected by the planner's session
feedback are translated, so historical data can be read without migrating
stored values (#178 owns that surface).

``chose_something_else`` is deliberately **unresolved** here: mapping it to
``no-longer-matters`` or ``replaced`` is the one user decision #178 settles.
Until then :func:`commitment_reason_from_legacy` returns ``None`` for it rather
than inventing a default. #178 extends this module; no other module maps reasons.
"""

from __future__ import annotations

import enum


class CommitmentStatus(enum.StrEnum):
    """The lifecycle of one commitment. ``open`` is the only non-terminal state."""

    open = "open"
    kept = "kept"
    moved = "moved"
    dropped = "dropped"


class CommitmentReason(enum.StrEnum):
    """The closed eight-reason taxonomy (design record §5.11)."""

    no_cue = "no-cue"
    capacity = "capacity"
    too_hard = "too-hard"
    unclear = "unclear"
    avoidance = "avoidance"
    no_longer_matters = "no-longer-matters"
    context_changed = "context-changed"
    replaced = "replaced"


COMMITMENT_REASONS: tuple[str, ...] = tuple(reason.value for reason in CommitmentReason)

# The five values `SessionFeedbackForm` already collects (`SessionMissedReason`),
# translated at the boundary. #178 may add `chose_something_else` once decided.
LEGACY_MISSED_REASON_MAP: dict[str, CommitmentReason] = {
    "tired": CommitmentReason.capacity,
    "interrupted": CommitmentReason.context_changed,
    "avoiding": CommitmentReason.avoidance,
    "unclear_what_to_do": CommitmentReason.unclear,
}
UNRESOLVED_LEGACY_REASONS: frozenset[str] = frozenset({"chose_something_else"})


def commitment_reason_from_legacy(value: str | None) -> CommitmentReason | None:
    """Translate a legacy session-missed reason; ``None`` means not yet decided."""
    if value is None:
        return None
    return LEGACY_MISSED_REASON_MAP.get(value)


def reason_required_for(status: CommitmentStatus | str) -> bool:
    """A reason is required whenever the status is not ``kept`` (§5.7)."""
    return CommitmentStatus(status) is not CommitmentStatus.kept


def validate_reason(status: CommitmentStatus | str, reason: CommitmentReason | str | None) -> None:
    """Reject a resolution whose reason is missing, present, or off-taxonomy."""
    status_value = CommitmentStatus(status)
    if reason is None:
        if reason_required_for(status_value):
            raise ValueError(f"A reason is required when a commitment is {status_value.value}.")
        return
    try:
        CommitmentReason(reason)
    except ValueError as exc:
        raise ValueError(f"Unknown commitment reason: {reason!r}") from exc
    if status_value is CommitmentStatus.kept:
        raise ValueError("A kept commitment carries no reason.")
