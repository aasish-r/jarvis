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


class UserSettingsResponse(BaseModel):
    id: str
    push_level: int
    enabled_widgets: list[str]
    rail_collapsed_by_page: dict
    show_planner_setup: bool = True
    coach_sources: CoachSources = Field(default_factory=CoachSources)

    model_config = {"from_attributes": True}


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
    show_planner_setup: bool | None = None
    coach_sources: CoachSourcesUpdate | None = None
