from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

LifeArea = Literal["work", "personal"]


class GoalCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    why: str = ""
    category: str = "general"
    life_area: LifeArea = "personal"
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    deadline: date | None = None


class GoalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    why: str | None = None
    category: str | None = None
    life_area: LifeArea | None = None
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float | None = None
    deadline: date | None = None
    status: str | None = None


class GoalResponse(BaseModel):
    id: str
    name: str
    description: str
    why: str
    category: str
    life_area: LifeArea
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float
    deadline: date | None = None
    status: str
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class GoalStatusUpdate(BaseModel):
    status: Literal["active", "inactive", "completed"]


class GoalProgressCreate(BaseModel):
    note: str
    sentiment: int = 3
    date: date


class GoalProgressResponse(BaseModel):
    id: str
    goal_id: str
    note: str
    sentiment: int
    status: str
    date: date
    created_at: datetime

    model_config = {"from_attributes": True}
