from pydantic import BaseModel, ConfigDict, Field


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

    model_config = {"from_attributes": True}


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
    show_planner_setup: bool | None = None
    memory_enabled: bool | None = None
    coach_sources: CoachSourcesUpdate | None = None
    coach_methods: CoachMethodsUpdate | None = None
