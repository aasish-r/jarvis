from datetime import date, datetime
from typing import Union
from pydantic import BaseModel


class MentalFitnessLogCreate(BaseModel):
    date: date
    session_type: str
    duration_minutes: Union[int, None] = None
    mood_score: Union[int, None] = None
    energy_level: Union[int, None] = None
    distraction_count: Union[int, None] = None
    flow_state: Union[bool, None] = None
    emotional_notes: Union[str, None] = None


class MentalFitnessLogUpdate(BaseModel):
    date: Union[date, None] = None
    session_type: Union[str, None] = None
    duration_minutes: Union[int, None] = None
    mood_score: Union[int, None] = None
    energy_level: Union[int, None] = None
    distraction_count: Union[int, None] = None
    flow_state: Union[bool, None] = None
    emotional_notes: Union[str, None] = None
    status: Union[str, None] = None


class MentalFitnessLogResponse(BaseModel):
    id: str
    date: date
    session_type: str
    duration_minutes: Union[int, None] = None
    mood_score: Union[int, None] = None
    energy_level: Union[int, None] = None
    distraction_count: Union[int, None] = None
    flow_state: Union[bool, None] = None
    emotional_notes: Union[str, None] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}