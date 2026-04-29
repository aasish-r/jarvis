from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel


class NutritionCreate(BaseModel):
    date: date
    meal_type: str
    description: str
    calories: Optional[int] = None
    water_ml: Optional[int] = None
    is_cheat_meal: bool = False
    notes: Optional[str] = None
    source_id: Optional[str] = None


class NutritionUpdate(BaseModel):
    date: Optional[date] = None
    meal_type: Optional[str] = None
    description: Optional[str] = None
    calories: Optional[int] = None
    water_ml: Optional[int] = None
    is_cheat_meal: Optional[bool] = None
    notes: Optional[str] = None
    source_id: Optional[str] = None
    status: Optional[str] = None


class NutritionResponse(BaseModel):
    id: str
    user_id: str
    date: date
    meal_type: str
    description: str
    calories: Optional[int]
    water_ml: Optional[int]
    is_cheat_meal: bool
    notes: Optional[str]
    source_id: Optional[str]
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}