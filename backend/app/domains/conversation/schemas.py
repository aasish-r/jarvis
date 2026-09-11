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


class ConversationOut(BaseModel):
    id: str
    status: str
    messages: list[MessageOut]


class TurnRequest(BaseModel):
    message: str
