from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domains.settings.surfaces import SURFACE_VIEW_IDS, normalize_surfaces

SurfaceViewId = Literal[SURFACE_VIEW_IDS]  # type: ignore[valid-type]


class SurfaceEntry(BaseModel):
    """One added view: a self-fetching view id and the props it opens with."""

    model_config = ConfigDict(extra="forbid")

    view_id: SurfaceViewId
    props: dict = Field(default_factory=dict)


def _drop_empty_screens(screens: list[list[SurfaceEntry]]) -> list[list[SurfaceEntry]]:
    return [screen for screen in screens if screen]


class Surfaces(BaseModel):
    """Every surface's screens. An empty screen is never stored."""

    model_config = ConfigDict(extra="forbid")

    home: list[list[SurfaceEntry]] = Field(default_factory=list)
    health: list[list[SurfaceEntry]] = Field(default_factory=list)

    @field_validator("home", "health")
    @classmethod
    def _no_empty_screens(cls, screens: list[list[SurfaceEntry]]) -> list[list[SurfaceEntry]]:
        return _drop_empty_screens(screens)


class CoachSources(BaseModel):
    """What the coach may read, one switch per family (defaults are conservative)."""

    journal: bool = True
    calendar_timetable: bool = True
    activity_health: bool = False
    cycle: bool = False


class CoachSourcesUpdate(BaseModel):
    """Partial consent update: only the families sent change; the rest keep their value."""

    model_config = ConfigDict(extra="forbid")

    journal: bool | None = None
    calendar_timetable: bool | None = None
    activity_health: bool | None = None
    cycle: bool | None = None


class CoachMethods(BaseModel):
    """The optional coaching strategies currently in play (all on by default).

    Core rules — ask don't prescribe, reason-bearing resolution, honest numbers,
    no shame mechanics — are not fields here because they cannot be switched off.
    """

    anchor_if_then: bool = True
    smallest_step: bool = True
    obstacle_contrast: bool = True
    coping_plan: bool = True
    fresh_start: bool = True


class CoachMethodsUpdate(BaseModel):
    """Partial method update: only the methods sent change; unknown keys are 422."""

    model_config = ConfigDict(extra="forbid")

    anchor_if_then: bool | None = None
    smallest_step: bool | None = None
    obstacle_contrast: bool | None = None
    coping_plan: bool | None = None
    fresh_start: bool | None = None


class UserSettingsResponse(BaseModel):
    id: str
    push_level: int
    enabled_widgets: list[str]
    rail_collapsed_by_page: dict
    show_planner_setup: bool = True
    memory_enabled: bool = True
    coach_sources: CoachSources = Field(default_factory=CoachSources)
    coach_methods: CoachMethods = Field(default_factory=CoachMethods)
    surfaces: Surfaces = Field(default_factory=Surfaces)

    model_config = {"from_attributes": True}

    @field_validator("surfaces", mode="before")
    @classmethod
    def _normalize_surfaces(cls, value):
        # A stored row older than the allowlist must never break the read.
        return normalize_surfaces(value) if isinstance(value, dict) else value


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
    show_planner_setup: bool | None = None
    memory_enabled: bool | None = None
    coach_sources: CoachSourcesUpdate | None = None
    coach_methods: CoachMethodsUpdate | None = None
    #: Only the surfaces sent are replaced (whole screen lists); the rest keep their value.
    surfaces: Surfaces | None = None
