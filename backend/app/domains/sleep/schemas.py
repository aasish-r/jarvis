from datetime import date as Date
from datetime import datetime, time

from pydantic import BaseModel


class SleepLogCreate(BaseModel):
    date: Date
    bed_time: time | None = None
    wake_time: time | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None


class SleepLogUpdate(BaseModel):
    date: Date | None = None
    bed_time: time | None = None
    wake_time: time | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None
    status: str | None = None


class SleepLogResponse(BaseModel):
    id: str
    date: Date
    bed_time: time | None = None
    wake_time: time | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
