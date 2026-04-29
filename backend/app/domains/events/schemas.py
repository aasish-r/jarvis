from datetime import date, datetime
from typing import Union
from pydantic import BaseModel


class GenericEventCreate(BaseModel):
    date: date
    event_type: str
    category: Union[str, None] = None
    title: str
    data: dict = {}


class GenericEventUpdate(BaseModel):
    date: Union[date, None] = None
    event_type: Union[str, None] = None
    category: Union[str, None] = None
    title: Union[str, None] = None
    data: Union[dict, None] = None
    status: Union[str, None] = None


class GenericEventResponse(BaseModel):
    id: str
    date: date
    event_type: str
    category: Union[str, None] = None
    title: str
    data: dict
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}