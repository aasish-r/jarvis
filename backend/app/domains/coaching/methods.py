"""The coach's method as data, not prompt prose (#184, Ruling 22).

Anchoring is one of the best-evidenced behaviour mechanisms we have (implementation
intentions: "after I pour coffee, I will…"). Ruling 22 therefore makes the method a
first-class contract rather than a sentence buried in a system prompt — but a user
may legitimately prefer reminders, accountability, or just a clear list, so the
*optional* methods are a setting.

Two layers are deliberately separate:

- **Core rules** are fixed structure. They cannot be switched off, because they
  are what keeps the coach honest: ask rather than prescribe, resolve an item
  with a reason, state real sample sizes, and never use shame (streaks, scores,
  debt). They live in code, not in ``UserSettings``.
- **``CoachMethod`` values** are named optional strategies the user may enable or
  disable. The capability reads the enabled set as a contract; the model must
  never invent a method the user switched off.

The method catalogue is here; the storage keys, all-on default and normalizer
live in ``app.domains.settings.methods`` so settings does not import coaching.
``enabled_methods`` accepts either a ``UserSettings`` row or a plain mapping, so
prompt builders and tests can use it without a database.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.domains.settings.methods import normalize_coach_methods
from app.domains.settings.models import UserSettings


@dataclass(frozen=True)
class CoachMethod:
    """One optional strategy: what it does, when it fits, and one example."""

    key: str
    name: str
    what_it_does: str
    when_it_applies: str
    example: str


COACH_METHODS: tuple[CoachMethod, ...] = (
    CoachMethod(
        key="anchor_if_then",
        name="Anchor with if–then",
        what_it_does=(
            "Attach the behaviour to a cue that already happens every day, and say the "
            "response out loud: after I pour coffee, I will put on my running shoes."
        ),
        when_it_applies=(
            "When the miss was a missing trigger — the user meant to act but it never "
            "came up — or when a behaviour is starting from nothing."
        ),
        example="After I pour my morning coffee, I'll put on my running shoes.",
    ),
    CoachMethod(
        key="smallest_step",
        name="Smallest step",
        what_it_does=(
            "Shrink the action until it is too small to skip, so the plan survives a "
            "bad day instead of needing a fresh burst of motivation."
        ),
        when_it_applies=(
            "When the stated plan is too hard, or when capacity is genuinely short this week."
        ),
        example="Not a 5k — ten minutes around the block, and that counts.",
    ),
    CoachMethod(
        key="obstacle_contrast",
        name="Obstacle contrast",
        what_it_does=(
            "Name the obstacle in advance and pair it with the response, so the plan "
            "already contains the hard moment."
        ),
        when_it_applies=(
            "When the same obstacle has derailed this behaviour before: rain, a late "
            "meeting, a tired evening."
        ),
        example="If it's raining at 7, I'll run on the treadmill instead.",
    ),
    CoachMethod(
        key="coping_plan",
        name="Coping plan",
        what_it_does=(
            "Decide how to recover after a lapse before it happens, so one missed day "
            "does not become a stopped plan."
        ),
        when_it_applies=(
            "When the user has just missed and is at risk of dropping the whole plan, "
            "or says they always fall off after one slip."
        ),
        example="If I miss Tuesday, Thursday's run is still on — no catching up.",
    ),
    CoachMethod(
        key="fresh_start",
        name="Fresh start",
        what_it_does=(
            "Treat a changed context as a new plan rather than a failed old one: keep "
            "what still fits and rewrite what does not."
        ),
        when_it_applies=(
            "When the context changed — a move, a new job, an injury — and the old "
            "plan no longer describes the user's week."
        ),
        example="The old morning slot is gone; what does a realistic week look like now?",
    ),
)

COACH_METHOD_BY_KEY: dict[str, CoachMethod] = {method.key: method for method in COACH_METHODS}

# Ruling 22 / HANDOFF §16: these are structure, not preference. Wording is
# imperative because the coach reads it as a constraint, not as advice.
CORE_RULES: tuple[str, ...] = (
    "Ask, don't prescribe: offer a plan and ask; never hand one down.",
    "Take the user's gesture as the record: done or dropped; a reason is optional, never invented.",
    "Use honest numbers: any claim about behaviour states its sample size.",
    "No shame mechanics: no streaks, no scores, no debt.",
)


def _method_map(settings: UserSettings | Mapping[str, bool] | None) -> dict[str, bool]:
    if settings is None:
        raw: Mapping[str, bool] | None = None
    elif isinstance(settings, Mapping):
        raw = settings
    else:
        raw = getattr(settings, "coach_methods", None)
    return normalize_coach_methods(raw)


def enabled_methods(
    settings: UserSettings | Mapping[str, bool] | None,
) -> tuple[CoachMethod, ...]:
    """The optional methods this user allows, in declaration order."""
    enabled = _method_map(settings)
    return tuple(method for method in COACH_METHODS if enabled.get(method.key, False))


def method_is_enabled(settings: UserSettings | Mapping[str, bool] | None, key: str) -> bool:
    """Whether one method is enabled; an unknown key is never enabled."""
    if key not in COACH_METHOD_BY_KEY:
        return False
    return _method_map(settings).get(key, False)


def describe_enabled_methods(settings: UserSettings | Mapping[str, bool] | None) -> str:
    """Deterministic prose the prompt or capability can hand to the model.

    The core rules are always stated, because they are not negotiable; the
    optional set is stated explicitly so the model cannot invent a switched-off
    method. With everything off the instruction is still usable: ask what would
    help and offer a plain plan.
    """
    methods = enabled_methods(settings)
    core = " ".join(CORE_RULES)
    if not methods:
        return (
            f"{core} No optional method is enabled: ask what would help and offer a "
            "plain, concrete plan instead."
        )
    described = " ".join(
        f"{method.name} ({method.key}): {method.what_it_does} Use it when "
        f"{method.when_it_applies} Example: {method.example}"
        for method in methods
    )
    return (
        f"{core} Optional methods in play — use only these, never one that is "
        f"switched off: {described}"
    )
