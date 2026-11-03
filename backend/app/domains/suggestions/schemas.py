from datetime import date, datetime, time

from pydantic import BaseModel, Field

from app.domains.tasks.schemas import RepeatRuleInput


class SuggestionResponse(BaseModel):
    id: str
    type: str
    body_text: str
    parsed_data: dict
    goal_id: str | None = None
    confidence: float | None = None
    goal_name: str | None = None
    # The referenced learning's current title for a `learning_evidence` row (the
    # stored `parsed_data` carries only `learning_id`). Attached by the reads
    # that feed the review surface, the way `goal_name` is.
    learning_title: str | None = None
    input_source_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuggestionEdit(BaseModel):
    body_text: str


class SuggestionFieldsEdit(BaseModel):
    """The task-shaped fields a staged suggestion can be edited field by field.

    Shared by the Pane's direct edit (``PATCH /api/suggestions/{id}/fields``) and
    the Assistant's ``suggestions.update`` Capability, so both write paths accept
    exactly one vocabulary. Omitted keys are left alone; an explicit ``null``
    clears a field (``repeat: null`` stops a planned repeat). The service converts
    to the JSON-native values ``parsed_data`` stores.
    """

    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    estimated_minutes: int | None = Field(default=None, ge=1)
    effort_level: str | None = None
    effort_category: str | None = None
    repeat: RepeatRuleInput | None = None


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
