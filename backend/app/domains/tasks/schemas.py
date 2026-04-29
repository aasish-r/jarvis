from datetime import date, datetime

from pydantic import BaseModel


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: date | None = None
    goal_id: str | None = None
    source_id: str | None = None
    ai_reasoning: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: int | None = None
    status: str | None = None
    due_date: date | None = None
    goal_id: str | None = None
    source_id: str | None = None
    ai_reasoning: str | None = None


class TaskResponse(BaseModel):
    id: str
    user_id: str
    title: str
    description: str | None
    priority: int
    status: str
    due_date: date | None
    goal_id: str | None
    source_id: str | None
    ai_reasoning: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
