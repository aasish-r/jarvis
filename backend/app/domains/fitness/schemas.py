from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel


class FitnessCreate(BaseModel):
    date: date
    log_type: str
    exercise_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    value: Optional[float] = None
    unit: Optional[str] = None
    is_pr: bool = False
    body_weight_kg: Optional[float] = None
    notes: Optional[str] = None
    source_id: Optional[str] = None


class FitnessUpdate(BaseModel):
    date: Optional[date] = None
    log_type: Optional[str] = None
    exercise_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    value: Optional[float] = None
    unit: Optional[str] = None
    is_pr: Optional[bool] = None
    body_weight_kg: Optional[float] = None
    notes: Optional[str] = None
    source_id: Optional[str] = None
    status: Optional[str] = None


class FitnessResponse(BaseModel):
    id: str
    user_id: str
    date: date
    log_type: str
    exercise_name: Optional[str]
    duration_minutes: Optional[int]
    value: Optional[float]
    unit: Optional[str]
    is_pr: bool
    body_weight_kg: Optional[float]
    notes: Optional[str]
    source_id: Optional[str]
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}