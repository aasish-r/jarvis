from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel


class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    priority: int = 3
    due_date: Optional[date] = None
    goal_id: Optional[str] = None
    source_id: Optional[str] = None
    ai_reasoning: Optional[str] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[int] = None
    status: Optional[str] = None
    due_date: Optional[date] = None
    goal_id: Optional[str] = None
    source_id: Optional[str] = None
    ai_reasoning: Optional[str] = None


class TaskResponse(BaseModel):
    id: str
    user_id: str
    title: str
    description: Optional[str]
    priority: int
    status: str
    due_date: Optional[date]
    goal_id: Optional[str]
    source_id: Optional[str]
    ai_reasoning: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}