from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.ai.view_summaries import with_summary


class ActionMemoryOut(BaseModel):
    """The memory a ``memory.remember`` action saved (#556). Never a private value."""

    memory_id: str | None
    saved_under: str | None
    private: bool
    active: bool


class ActionOut(BaseModel):
    """A reversible write the Assistant applied during a turn, with undo state."""

    id: str
    capability_name: str
    label: str
    status: str
    undoable: bool
    memory: ActionMemoryOut | None = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    view_references: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("view_references")
    @classmethod
    def _with_summaries(cls, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Every View Reference leaves the API with its phone ``summary`` (not stored)."""
        return [with_summary(ref) for ref in refs]

    attachments: list[dict[str, Any]] = Field(default_factory=list)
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


class TurnAttachment(BaseModel):
    """An image attached to a turn (#147), carried inline on the JSON request.

    The client (Android composer, #137) downscales the picked photo and sends it
    as base64. ``media_type`` is the image MIME type the bytes should be
    interpreted as (``image/jpeg``, ``image/png``, …); ``data`` is the raw base64
    payload without a data-URL prefix.
    """

    media_type: str = "image/jpeg"
    data: str


class TurnRequest(BaseModel):
    message: str
    # Optional so a text-only turn is unchanged and older clients stay valid.
    attachment: TurnAttachment | None = None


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
    action_id: str | None = None
    """The recorded ``AssistantAction`` id, returned for undo on ambient writes.

    An ambient action appends no Conversation message (``message_id`` stays
    null), so the View Component's own toast owns Undo through this id.
    """
    views: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("views")
    @classmethod
    def _with_summaries(cls, views: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [with_summary(view) for view in views]

    output: dict[str, Any] | None = None
    message: str = ""
