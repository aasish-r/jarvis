"""Curated routing vocabulary for Capability namespaces.

A namespace's Capability *names* already define its vocabulary: their tokens
are matched directly (e.g. ``nutrition.log_meal`` contributes ``nutrition``,
``log`` and ``meal``). This table adds the domain synonyms a user is likely to
type that do not appear in a name -- ``dinner`` for nutrition, ``gym`` for
fitness, and so on.

The table is hand-curated on purpose. Routing used to mine keywords from the
free-text descriptions, but common English words in that prose (``low``,
``current``, ``change``) matched unrelated turns and narrowed the tool set to
the wrong namespace, silently starving the right Capability of its tools. A
user logging "low fat greek yoghurt" was routed to ``settings`` and the
assistant never saw ``nutrition.log_meal``.

Maintenance: add a namespace here when a new domain lands. A namespace without
an entry still routes by name, and the router's full-catalog fallback keeps
every Capability reachable regardless.

This table is the curated source the registry projects onto each Capability's
``route_tokens`` metadata (ADR-0012). The router reads that metadata, not this
table, so a Capability's synonyms travel with the Capability it routes.
"""

from collections.abc import Iterable
from dataclasses import replace

from app.ai.capabilities.contract import Capability

NAMESPACE_ROUTING_KEYWORDS: dict[str, frozenset[str]] = {
    "tasks": frozenset(
        {
            "backlog",
            "bill",
            "bills",
            "board",
            "daily",
            "day",
            "days",
            "due",
            "estimate",
            "everyday",
            "habit",
            "habits",
            "monthly",
            "overdue",
            "priority",
            "priorities",
            "recurring",
            "rent",
            "repeat",
            "repeats",
            "routine",
            "todo",
            "todos",
            "weekly",
        }
    ),
    "planner": frozenset(
        {
            "agenda",
            "block",
            "blocks",
            "calendar",
            "end",
            "every",
            "focus",
            "focusing",
            "meeting",
            "meetings",
            "plan",
            "planner",
            "planning",
            "repeat",
            "repeats",
            "recurring",
            "schedule",
            "scheduled",
            "slot",
            "slots",
            "start",
            "today",
            "tomorrow",
            "weekdays",
        }
    ),
    "goals": frozenset(
        {
            "goal",
            "goals",
            "milestone",
            "milestones",
            "objective",
            "objectives",
            "target",
            "targets",
        }
    ),
    "guidelines": frozenset(
        {
            "budget",
            "budgets",
            "constraint",
            "constraints",
            "guideline",
            "guidelines",
            "rule",
            "rules",
            "strictness",
        }
    ),
    "notes": frozenset(
        {
            "gift",
            "gifts",
            "idea",
            "ideas",
            "inspiration",
            "recommend",
            "recommendation",
            "recommendations",
            "suggest",
            "suggestion",
            "suggestions",
            "wishlist",
        }
    ),
    "journal": frozenset(
        {
            "diary",
            "journal",
            "journaled",
            "journaling",
            "reflect",
            "reflected",
            "reflecting",
            "reflection",
            "reflections",
            "reflects",
            "vent",
            "vented",
        }
    ),
    "settings": frozenset(
        {
            "config",
            "configuration",
            "integrations",
            "notification",
            "notifications",
            "preferences",
            "setting",
            "settings",
            "timezone",
            "widgets",
        }
    ),
    "sleep": frozenset(
        {
            "bedtime",
            "insomnia",
            "nap",
            "naps",
            "night",
            "sleep",
            "sleeping",
            "slept",
            "wake",
            "woke",
        }
    ),
    "mental": frozenset(
        {
            "anxiety",
            "calm",
            "energy",
            "feeling",
            "feelings",
            "journaling",
            "meditate",
            "meditation",
            "mental",
            "mindfulness",
            "mood",
            "moods",
            "stress",
            "therapy",
        }
    ),
    "nutrition": frozenset(
        {
            "ate",
            "beverage",
            "breakfast",
            "calorie",
            "calories",
            "carbs",
            "consume",
            "consumed",
            "diet",
            "dinner",
            "drink",
            "drinks",
            "eat",
            "eaten",
            "eating",
            "food",
            "foods",
            "kcal",
            "lunch",
            "macro",
            "macros",
            "meal",
            "meals",
            "nutrition",
            "portion",
            "portions",
            "protein",
            "recipe",
            "serving",
            "snack",
            "snacks",
            "water",
        }
    ),
    "fitness": frozenset(
        {
            "active",
            "activity",
            "bike",
            "body",
            "cycle",
            "cycling",
            "deficit",
            "exercise",
            "exercised",
            "fitness",
            "gym",
            "run",
            "running",
            "scale",
            "step",
            "steps",
            "surplus",
            "trained",
            "training",
            "walk",
            "walking",
            "weigh",
            "weighed",
            "weight",
            "workout",
            "workouts",
        }
    ),
}


def with_route_tokens(capabilities: Iterable[Capability]) -> tuple[Capability, ...]:
    """Project this table onto each Capability's ``route_tokens`` metadata.

    The router derives its vocabulary from ``Capability.route_tokens`` (ADR-0012)
    rather than reading this table, so the curated synonyms live on the
    Capability the router already holds. The projection is additive: a
    Capability's own ``route_tokens`` are unioned with its namespace's curated
    synonyms, so declaring its own tokens never drops the namespace vocabulary.
    """

    return tuple(
        replace(
            capability,
            route_tokens=capability.route_tokens
            | NAMESPACE_ROUTING_KEYWORDS.get(
                capability.namespace or capability.name.split(".", 1)[0], frozenset()
            ),
        )
        for capability in capabilities
    )
