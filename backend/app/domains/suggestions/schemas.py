from datetime import datetime

from pydantic import BaseModel


class SuggestionResponse(BaseModel):
    id: str
    type: str
    body_text: str
    parsed_data: dict
    goal_id: str | None = None
    goal_name: str | None = None
    input_source_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuggestionEdit(BaseModel):
    body_text: str


class BulkActionItem(BaseModel):
    id: str
    action: str  # "approve" or "dismiss"


class BulkActionRequest(BaseModel):
    actions: list[BulkActionItem]
