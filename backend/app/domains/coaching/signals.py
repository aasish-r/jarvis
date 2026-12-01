"""The Signal value type and the deterministic priority/cooldown conventions.

A detector (a "read") returns ``Signal`` values. The framework treats them as
facts: it never invents a signal, and a signal whose ``sample_size`` is below
its declared ``minimum`` can never be selected (Ruling 3 — every pattern is
stated with its count).

Priority is static in v1 (design record §12 B2): it never learns from answers.
Activity only enters the framework through cooldowns and suppression.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

SignalSeverity = Literal["info", "warning", "critical"]

SIGNAL_SEVERITIES: tuple[SignalSeverity, ...] = ("info", "warning", "critical")

# Priority families fixed by the design record (§12 B2). Lower wins.
PRIORITY_DUE_TASK = 100
PRIORITY_FRESH_JOURNAL = 200
PRIORITY_PATTERN = 300
#: A board card parked a long time or moved repeatedly (#222): a task fact that
#: sits between a due task and an abstract pattern.
PRIORITY_TASK_STALE = 250

# Proposed family cooldowns and the two-ignore decay (confirmed at Gate A).
COOLDOWN_DUE_TASK = timedelta(days=1)
COOLDOWN_FRESH_JOURNAL = timedelta(days=3)
COOLDOWN_PATTERN = timedelta(days=14)
COOLDOWN_TASK_STALE = timedelta(days=7)
TWO_IGNORES_SUPPRESSION = timedelta(days=30)

SIGNAL_OUTCOMES: tuple[str, ...] = ("ignored", "answered", "done", "dropped")

#: The signal kind an overdue task raises. Its one delivery form is the bell
#: check-back; it is on the instant allowlist, and the instant tier is bell-only
#: in this wave, so the surface is a priority bell item and never a push.
TASK_OVERDUE_SIGNAL_KIND = "task_overdue"

#: The kind of the evening rule check's journal prompt (#552). It is not a
#: detector on ``SIGNAL_READS``: the evening job raises at most one a day, about
#: one Planning rule memory (``ref_type`` ``memory``, ``ref_id`` its id), and it
#: sits beside the digest cap rather than inside it.
RULE_BROKEN_SIGNAL_KIND = "rule_broken"
RULE_BROKEN_REF_TYPE = "memory"


@dataclass(frozen=True, slots=True)
class Signal:
    """One deterministic observation, ready to be worded by the coach.

    ``kind`` identifies the detector and keys the state row; ``id`` is derived
    from ``(kind, ref_type, ref_id)`` so re-reading the same condition always
    maps to the same row. ``ref_type``/``ref_id`` are both-or-neither: a signal
    either hangs off a record (a task, slot, journal entry) or it is a ref-less
    pattern.
    """

    kind: str
    priority: int
    severity: SignalSeverity
    sample_size: int
    minimum: int
    statement: str
    question: str
    cooldown: timedelta
    due_at: date | None = None
    ref_type: str | None = None
    ref_id: str | None = None

    def __post_init__(self) -> None:
        if not self.kind:
            raise ValueError("Signal.kind must not be empty")
        if self.priority <= 0:
            raise ValueError("Signal.priority must be positive (lower wins)")
        if self.severity not in SIGNAL_SEVERITIES:
            raise ValueError(f"Signal.severity must be one of {SIGNAL_SEVERITIES}")
        if self.minimum < 1:
            raise ValueError("Signal.minimum must be at least 1")
        if self.sample_size < 0:
            raise ValueError("Signal.sample_size must not be negative")
        if self.cooldown < timedelta(0):
            raise ValueError("Signal.cooldown must not be negative")
        if (self.ref_type is None) != (self.ref_id is None):
            raise ValueError("Signal.ref_type and Signal.ref_id must be set together")

    @property
    def id(self) -> str:
        """Stable identity of this signal condition; also the state-row identity."""
        return f"{self.kind}:{self.ref_type or ''}:{self.ref_id or ''}"

    @property
    def is_grounded(self) -> bool:
        """True when the sample is large enough to state the observation."""
        return self.sample_size >= self.minimum


__all__ = [
    "COOLDOWN_DUE_TASK",
    "COOLDOWN_FRESH_JOURNAL",
    "COOLDOWN_PATTERN",
    "COOLDOWN_TASK_STALE",
    "PRIORITY_DUE_TASK",
    "PRIORITY_FRESH_JOURNAL",
    "PRIORITY_PATTERN",
    "PRIORITY_TASK_STALE",
    "RULE_BROKEN_REF_TYPE",
    "RULE_BROKEN_SIGNAL_KIND",
    "SIGNAL_OUTCOMES",
    "SIGNAL_SEVERITIES",
    "TASK_OVERDUE_SIGNAL_KIND",
    "TWO_IGNORES_SUPPRESSION",
    "Signal",
    "SignalSeverity",
]
