from datetime import date as Date
from datetime import datetime
from typing import Any, Literal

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


class FocusOverviewBlock(BaseModel):
    status: Literal["clean", "distracted"]
    distraction_minutes: int


class FocusSummary(BaseModel):
    required_focus_minutes: int | None = None
    today_focus_minutes: int
    in_block_distraction_minutes: int
    blocks: list[FocusOverviewBlock]


class FocusGuidelineEvidence(BaseModel):
    id: str
    text: str
    status: Literal["on_track", "behind", "awaiting_evidence"]
    detail: str


class FocusSignal(BaseModel):
    kind: str
    headline: str
    body: str
    evidence: str
    comparison: dict[str, Any] = {}


class FocusTrendDay(BaseModel):
    day: str
    focus_quality: float | None = None
    work_quality: float | None = None
    planned_min: int = 0
    focused_min: int = 0
    opens: int = 0
    below_baseline: bool = False
    required_focus_minutes: int | None = None
    in_block_distraction_minutes: int = 0
    day_distraction_minutes: int = 0


class FocusFollowThrough(BaseModel):
    done: int
    missed: int
    rate: float


class FocusRupture(BaseModel):
    label: str
    opens: int


class FocusPlanVsReality(BaseModel):
    planned_min: int
    focused_min: int
    note: str | None = None


class FocusTrend(BaseModel):
    days: list[FocusTrendDay]
    follow_through: FocusFollowThrough
    top_ruptures: list[FocusRupture]
    plan_vs_reality: FocusPlanVsReality
    has_history: bool = False


class FocusCoachTodaySession(BaseModel):
    block_id: str
    title: str
    start: str
    end: str
    status: str | None = None
    feedback: dict[str, Any] | None = None


class FocusCoachToday(BaseModel):
    sessions: list[FocusCoachTodaySession]


class FocusSuggestion(BaseModel):
    kind: str
    headline: str
    body: str
    evidence: str
    composed: bool = False


class FocusCoachResponse(BaseModel):
    suggestions: list[FocusSuggestion]
    trend: FocusTrend
    today: FocusCoachToday


class FocusOverviewResponse(BaseModel):
    date: Date
    focus_summary: FocusSummary
    day_distractions: dict[str, Any]
    guidelines: list[FocusGuidelineEvidence]
    habits: list[FocusHabitCompletionResponse]
    progress: dict[str, Any]
    coaching: list[FocusSuggestion]
