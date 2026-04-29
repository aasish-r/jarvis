from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel


class NutritionCreate(BaseModel):
    date: Date
    meal_type: str
    description: str
    calories: int | None = None
    water_ml: int | None = None
    is_cheat_meal: bool = False
    notes: str | None = None
    source_id: str | None = None


class NutritionUpdate(BaseModel):
    date: Date | None = None
    meal_type: str | None = None
    description: str | None = None
    calories: int | None = None
    water_ml: int | None = None
    is_cheat_meal: bool | None = None
    notes: str | None = None
    source_id: str | None = None
    status: str | None = None


class NutritionResponse(BaseModel):
    id: str
    user_id: str
    date: Date
    meal_type: str
    description: str
    calories: int | None
    water_ml: int | None
    is_cheat_meal: bool
    notes: str | None
    source_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
