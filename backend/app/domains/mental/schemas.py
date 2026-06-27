from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel


class MentalFitnessLogCreate(BaseModel):
    date: Date
    session_type: str
    duration_minutes: int | None = None
    mood_score: int | None = None
    energy_level: int | None = None
    distraction_count: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None


class MentalFitnessLogUpdate(BaseModel):
    date: Date | None = None
    session_type: str | None = None
    duration_minutes: int | None = None
    mood_score: int | None = None
    energy_level: int | None = None
    distraction_count: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None
    status: str | None = None


class MentalFitnessLogResponse(BaseModel):
    id: str
    date: Date
    session_type: str
    duration_minutes: int | None = None
    mood_score: int | None = None
    energy_level: int | None = None
    distraction_count: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FocusHabitCreate(BaseModel):
    title: str
    match_keywords: list[str] | None = None
    active: bool = True
    sort_rank: int | None = None


class FocusHabitUpdate(BaseModel):
    title: str | None = None
    match_keywords: list[str] | None = None
    active: bool | None = None
    sort_rank: int | None = None


class FocusHabitResponse(BaseModel):
    id: str
    title: str
    match_keywords: list[str] | None = None
    active: bool
    sort_rank: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FocusHabitCompletionResponse(BaseModel):
    id: str
    title: str
    done: bool
    source: str | None = None
    evidence: str | None = None

    model_config = {"from_attributes": True}


class FocusDashboardStats(BaseModel):
    planned_focus_minutes: int
    actual_focus_minutes: int
    quality_score: float | None = None
    distraction_opens: int
    slipped_minutes: int


class FocusDashboardBlock(BaseModel):
    id: str
    start_time: str
    end_time: str
    title: str
    planned_minutes: int
    focused_minutes: int
    slipped_minutes: int
    opens: int
    top_distraction: str | None = None


class FocusDashboardDistraction(BaseModel):
    label: str
    opens: int
    active_minutes: int
    context: str


class FocusDashboardResponse(BaseModel):
    date: Date
    stats: FocusDashboardStats
    blocks: list[FocusDashboardBlock]
    top_distractions: list[FocusDashboardDistraction]
    habits: list[FocusHabitCompletionResponse]
