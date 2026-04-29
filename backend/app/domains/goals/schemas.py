from datetime import date, datetime

from pydantic import BaseModel


class GoalCreate(BaseModel):
    name: str
    description: str = ""
    category: str
    target_value: float | None = None
    target_unit: str | None = None
    deadline: date | None = None


class GoalUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float | None = None
    deadline: date | None = None
    status: str | None = None


class GoalResponse(BaseModel):
    id: str
    name: str
    description: str
    category: str
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float
    deadline: date | None = None
    status: str
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
