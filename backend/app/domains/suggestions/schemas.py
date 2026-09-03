from datetime import date, datetime

from pydantic import BaseModel, Field


class SuggestionResponse(BaseModel):
    id: str
    type: str
    body_text: str
    parsed_data: dict
    goal_id: str | None = None
    confidence: float | None = None
    goal_name: str | None = None
    input_source_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuggestionEdit(BaseModel):
    body_text: str


class PlanningSuggestionEdit(BaseModel):
    target_task_id: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None
    estimated_minutes: int | None = Field(default=None, ge=1)
    effort_category: str | None = None
    prefer_tomorrow: bool | None = None


class BulkActionItem(BaseModel):
    id: str
    action: str  # "approve" or "dismiss"


class BulkActionRequest(BaseModel):
    actions: list[BulkActionItem]
