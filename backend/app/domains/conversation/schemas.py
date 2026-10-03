from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ActionOut(BaseModel):
    """A reversible write the Assistant applied during a turn, with undo state."""

    id: str
    capability_name: str
    label: str
    status: str
    undoable: bool


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    view_references: list[dict[str, Any]] = Field(default_factory=list)
    actions: list[ActionOut] = Field(default_factory=list)
    created_at: datetime

    model_config = {"from_attributes": True}


class PendingSuggestionOut(BaseModel):
    """One pending bell suggestion, shaped for the Android bell (mockup C3).

    The card derives its text, high-priority treatment, goal link, and metadata
    row from these fields, so the key names mirror the web SuggestionResponse
    (``body_text``, ``parsed_data``, ``goal_name``, ``input_source_id``) rather
    than inventing a second vocabulary for the same record.
    """

    id: str
    type: str
    body_text: str
    parsed_data: dict[str, Any] = Field(default_factory=dict)
    goal_id: str | None = None
    goal_name: str | None = None
    input_source_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: str
    status: str
    messages: list[MessageOut]
    pending_suggestions: list[PendingSuggestionOut] = Field(default_factory=list)


class TurnRequest(BaseModel):
    message: str


class InvokeActionRequest(BaseModel):
    """A View Component action asking to invoke its allowlisted Capability."""

    component_id: str
    action_id: str
    params: dict[str, Any] = Field(default_factory=dict)


class SessionResolutionSeedRequest(BaseModel):
    """A focus-check-in notification asking to start a session-resolution turn."""

    slot_id: str


class InvokeActionResponse(BaseModel):
    status: str
    pending_action_id: str | None = None
    message_id: str | None = None
    views: list[dict[str, Any]] = Field(default_factory=list)
    output: dict[str, Any] | None = None
    message: str = ""
