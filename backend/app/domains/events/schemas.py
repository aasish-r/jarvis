from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel


class GenericEventCreate(BaseModel):
    date: Date
    event_type: str
    category: str | None = None
    title: str
    data: dict = {}


class GenericEventUpdate(BaseModel):
    date: Date | None = None
    event_type: str | None = None
    category: str | None = None
    title: str | None = None
    data: dict | None = None
    status: str | None = None


class GenericEventResponse(BaseModel):
    id: str
    date: Date
    event_type: str
    category: str | None = None
    title: str
    data: dict
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
