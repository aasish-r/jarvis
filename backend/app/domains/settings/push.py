"""Push-level semantics — the single control for how hard the coach pushes (#170).

Ruling 16: one **global** 1–5 intensity that sets three things together:

1. **Frequency of initiation** — how often the coach contacts the user
   unprompted. v1 expresses this as contact-class thresholds; per-signal caps
   and decay belong to the delivery policy (#177).
2. **Directness** — the wording ladder observation → question → challenge,
   embedded into every coach copy prompt through :func:`directness_guide`.
3. **Plan changes** — whether it proposes plan changes unprompted.

The level is global (one ``UserSettings`` row per user); per-domain levels are
deferred (EXECUTION §12.4). ``UserSettings.push_level`` defaults to
:data:`DEFAULT_PUSH_LEVEL` (3).

Producers of unprompted contact call
:func:`app.domains.settings.service.may_initiate` (or
:func:`allows_initiation` when they already hold the level). This module is
pure — no database imports — so prompt builders in ``app.ai`` can use it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

MIN_PUSH_LEVEL = 1
MAX_PUSH_LEVEL = 5
DEFAULT_PUSH_LEVEL = 3


class Initiation(StrEnum):
    """Classes of coach-initiated contact, ordered least → most direct."""

    REFLECTION = "reflection"
    """The weekly "your reflection is ready" bell item."""

    DAY_AHEAD = "day_ahead"
    """The evening "Plan tomorrow" bell item."""

    BOARD = "board"
    """The whiteboard's ambient coach line and item suggestions (#222)."""

    GOAL_NUDGE = "goal_nudge"
    """An unprompted nudge about a goal that is slipping or inactive."""

    PLAN_CHANGE = "plan_change"
    """An unprompted proposal to change the plan. No live producer yet (#176/#182)."""


@dataclass(frozen=True)
class PushLevel:
    """What one push level means and what unprompted contact it permits."""

    level: int
    name: str
    frequency: str
    directness: str
    allows: frozenset[Initiation]

    @property
    def initiates(self) -> bool:
        """Whether the coach may initiate any unprompted contact at all."""
        return bool(self.allows)

    @property
    def proposes_plan_changes(self) -> bool:
        """Whether the coach may propose plan changes unprompted."""
        return Initiation.PLAN_CHANGE in self.allows


PUSH_LEVELS: dict[int, PushLevel] = {
    1: PushLevel(
        level=1,
        name="Witness",
        frequency="Never initiates unprompted; speaks only on surfaces the user opens.",
        directness=(
            "Directness — observation only. Name what you noticed and stop. "
            "Do not ask a question, do not challenge, and do not propose a change."
        ),
        allows=frozenset(),
    ),
    2: PushLevel(
        level=2,
        name="Gentle",
        frequency="At most once a week — the weekly reflection.",
        directness=(
            "Directness — observation, then a soft question. Name what you noticed, "
            "then ask one gentle question. Do not challenge."
        ),
        allows=frozenset({Initiation.REFLECTION}),
    ),
    3: PushLevel(
        level=3,
        name="Balanced",
        frequency=("Daily at most — the weekly reflection and the evening day-ahead prompt."),
        directness=(
            "Directness — observation, then a direct question. Name what you noticed, "
            "then ask one clear question. Challenge only when the user asks."
        ),
        allows=frozenset({Initiation.REFLECTION, Initiation.DAY_AHEAD, Initiation.BOARD}),
    ),
    4: PushLevel(
        level=4,
        name="Direct",
        frequency=("A few times a week — adds a goal nudge when a goal is slipping or inactive."),
        directness=(
            "Directness — question first, challenge the slip. If the user's own words "
            "and what happened disagree, name the gap and ask about it. Use only the "
            "user's own past words; never shame."
        ),
        allows=frozenset(
            {Initiation.REFLECTION, Initiation.DAY_AHEAD, Initiation.BOARD, Initiation.GOAL_NUDGE}
        ),
    ),
    5: PushLevel(
        level=5,
        name="Rigorous",
        frequency=(
            "Whenever there is something worth saying — adds unprompted plan-change proposals."
        ),
        directness=(
            "Directness — challenge. Name the gap between what the user said mattered "
            "and what happened, then ask what will change. Warm, never shaming; never "
            "a generic productivity lecture."
        ),
        allows=frozenset(
            {
                Initiation.REFLECTION,
                Initiation.DAY_AHEAD,
                Initiation.BOARD,
                Initiation.GOAL_NUDGE,
                Initiation.PLAN_CHANGE,
            }
        ),
    ),
}


def semantics(level: int) -> PushLevel:
    """Return the semantics for a level, clamping unknown values into range."""
    clamped = min(max(level, MIN_PUSH_LEVEL), MAX_PUSH_LEVEL)
    return PUSH_LEVELS[clamped]


def allows_initiation(level: int, initiation: Initiation) -> bool:
    """Whether ``level`` permits this class of unprompted coach contact."""
    return initiation in semantics(level).allows


def directness_guide(level: int) -> str:
    """The directness clause every coach copy prompt embeds."""
    return semantics(level).directness
