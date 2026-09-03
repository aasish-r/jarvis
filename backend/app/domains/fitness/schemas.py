from datetime import date as Date
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.domains.suggestions.schemas import SuggestionResponse


class FitnessCreate(BaseModel):
    date: Date
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_milestone: bool = False
    notes: str | None = None
    source_id: str | None = None


class FitnessUpdate(BaseModel):
    date: Date | None = None
    log_type: str | None = None
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_milestone: bool | None = None
    calories_burned: float | None = None
    notes: str | None = None
    source_id: str | None = None
    status: str | None = None


class FitnessResponse(BaseModel):
    id: str
    user_id: str
    date: Date
    log_type: str
    exercise_name: str | None
    duration_minutes: int | None
    value: float | None
    unit: str | None
    is_milestone: bool
    calories_burned: float | None
    met_value: float | None
    calorie_source: str | None
    notes: str | None
    source_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WeightLogCreate(BaseModel):
    weight_kg: float
    date: Date
    notes: str | None = None


class WeightLogResponse(BaseModel):
    id: str
    user_id: str
    date: Date
    weight_kg: float
    notes: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    model_config = {"from_attributes": True}


class FitnessCaptureRequest(BaseModel):
    text: str
    source_type: Literal["fitness_page", "telegram"]
    date: Date | None = None


# CaptureSuggestion mirrors SuggestionResponse so the fitness capture endpoint and
# the bell endpoint return the same Suggestion shape (id, type, body_text,
# parsed_data, goal_id, goal_name, input_source_id, created_at).
CaptureSuggestion = SuggestionResponse


class FitnessCaptureResponse(BaseModel):
    input_source_id: str
    suggestions: list[SuggestionResponse]
    saved: list[dict[str, str | None]]
    resolution_issues: list[str]
