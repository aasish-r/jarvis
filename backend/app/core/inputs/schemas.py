from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel, Field


class InputCreate(BaseModel):
    type: str
    content: str
    date: Date
    metadata: dict | None = None


class InputResponse(BaseModel):
    id: str
    user_id: str
    type: str
    content: str
    date: Date
    extraction_status: str
    metadata: dict | None = Field(default=None, alias="metadata_")
    received_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}
