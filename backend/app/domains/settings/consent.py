"""Coach consent semantics (#171) — the single control for what the coach may read.

Four signal families, global per user, stored on ``UserSettings.coach_sources``:

| Family | Default | What it covers |
| --- | --- | --- |
| ``journal`` | on | Journal entries, reflections, and patterns derived from them. |
| ``calendar_timetable`` | on | Calendar busy/free cache, declared timetable, planner structure. |
| ``activity_health`` | **off** | Activity, sleep, attention telemetry, and health records. |
| ``cycle`` | **off** | Menstrual-cycle context. |

Switching a family off stops new coach reads and signals from it. Stored data is
kept — switching off deletes nothing and is reversible.

The map is normalized on read: missing keys fall back to their default and
unknown keys are ignored, so adding a family later does not break stored rows.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class ConsentFamily(StrEnum):
    """Families of data the coach may read, when the user allows it."""

    JOURNAL = "journal"
    CALENDAR_TIMETABLE = "calendar_timetable"
    ACTIVITY_HEALTH = "activity_health"
    CYCLE = "cycle"


@dataclass(frozen=True)
class ConsentFamilySpec:
    family: ConsentFamily
    label: str
    description: str
    default_enabled: bool


CONSENT_FAMILIES: tuple[ConsentFamilySpec, ...] = (
    ConsentFamilySpec(
        family=ConsentFamily.JOURNAL,
        label="Journal",
        description=(
            "Your journal entries, reflections, and the patterns the coach notices in them."
        ),
        default_enabled=True,
    ),
    ConsentFamilySpec(
        family=ConsentFamily.CALENDAR_TIMETABLE,
        label="Calendar and timetable",
        description=(
            "Your calendar's busy/free blocks, the timetable you declare, and your day plan."
        ),
        default_enabled=True,
    ),
    ConsentFamilySpec(
        family=ConsentFamily.ACTIVITY_HEALTH,
        label="Activity and health",
        description=(
            "Workouts, activity, sleep, attention, and health records. Off until you allow it."
        ),
        default_enabled=False,
    ),
    ConsentFamilySpec(
        family=ConsentFamily.CYCLE,
        label="Cycle",
        description="Menstrual-cycle context. Off until you allow it.",
        default_enabled=False,
    ),
)

DEFAULT_COACH_SOURCES: dict[str, bool] = {
    spec.family.value: spec.default_enabled for spec in CONSENT_FAMILIES
}


def normalize_coach_sources(raw: Mapping[str, bool] | None) -> dict[str, bool]:
    """Merge a stored consent map over the defaults, keeping only known families."""
    normalized = dict(DEFAULT_COACH_SOURCES)
    if raw:
        for family in ConsentFamily:
            if family.value in raw:
                normalized[family.value] = bool(raw[family.value])
    return normalized


def allows_read(coach_sources: Mapping[str, bool] | None, family: ConsentFamily) -> bool:
    """Whether the user's stored consent lets the coach read this family."""
    return normalize_coach_sources(coach_sources)[family.value]


def enabled_families(coach_sources: Mapping[str, bool] | None) -> list[ConsentFamily]:
    """The families the coach may currently read, in declaration order."""
    return [spec.family for spec in CONSENT_FAMILIES if allows_read(coach_sources, spec.family)]
