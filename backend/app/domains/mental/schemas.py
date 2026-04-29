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
