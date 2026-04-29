from datetime import date, datetime, time
from typing import Union
from pydantic import BaseModel


class SleepLogCreate(BaseModel):
    date: date
    bed_time: Union[time, None] = None
    wake_time: Union[time, None] = None
    quality_score: Union[int, None] = None
    nap_minutes: Union[int, None] = None
    notes: Union[str, None] = None


class SleepLogUpdate(BaseModel):
    date: Union[date, None] = None
    bed_time: Union[time, None] = None
    wake_time: Union[time, None] = None
    quality_score: Union[int, None] = None
    nap_minutes: Union[int, None] = None
    notes: Union[str, None] = None
    status: Union[str, None] = None


class SleepLogResponse(BaseModel):
    id: str
    date: date
    bed_time: Union[time, None] = None
    wake_time: Union[time, None] = None
    quality_score: Union[int, None] = None
    nap_minutes: Union[int, None] = None
    notes: Union[str, None] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}