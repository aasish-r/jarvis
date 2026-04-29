from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel


class FitnessCreate(BaseModel):
    date: Date
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool = False
    body_weight_kg: float | None = None
    notes: str | None = None
    source_id: str | None = None


class FitnessUpdate(BaseModel):
    date: Date | None = None
    log_type: str | None = None
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool | None = None
    body_weight_kg: float | None = None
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
    is_pr: bool
    body_weight_kg: float | None
    notes: str | None
    source_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
