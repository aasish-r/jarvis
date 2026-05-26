from datetime import date as Date
from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, Field


class NutritionCreate(BaseModel):
    date: Date
    meal_type: str
    description: str
    meal_name: str | None = None
    consumed_at_time: time | None = None
    total_kcal: float | None = Field(default=None, ge=0)
    total_protein_g: float | None = Field(default=None, ge=0)
    total_carbs_g: float | None = Field(default=None, ge=0)
    total_fat_g: float | None = Field(default=None, ge=0)
    total_fiber_g: float | None = Field(default=None, ge=0)
    water_ml: int | None = Field(default=None, ge=0)
    is_cheat_meal: bool = False
    notes: str | None = None
    source_id: str | None = None


class NutritionSkipCreate(BaseModel):
    date: Date
    # meal_type validated by service layer; allows ValueError → 400 mapping in
    # the route. Using Literal here would surface a 422 before the service
    # validation could run.
    meal_type: str


class NutritionUpdate(BaseModel):
    date: Date | None = None
    meal_type: str | None = None
    description: str | None = None
    meal_name: str | None = None
    consumed_at_time: time | None = None
    total_kcal: float | None = Field(default=None, ge=0)
    total_protein_g: float | None = Field(default=None, ge=0)
    total_carbs_g: float | None = Field(default=None, ge=0)
    total_fat_g: float | None = Field(default=None, ge=0)
    total_fiber_g: float | None = Field(default=None, ge=0)
    water_ml: int | None = Field(default=None, ge=0)
    is_cheat_meal: bool | None = None
    notes: str | None = None
    source_id: str | None = None
    status: str | None = None


class MealIngredientItem(BaseModel):
    # Mirrors frontend MealIngredient. Nullable fields here match DB columns
    # that allow null (food_item_id, fiber_g, grams_equivalent's frontend-side
    # nullability, macro fields). raw_text/kcal/confidence/source are non-null
    # in the DB, so they are non-null here too — service code coerces defaults
    # before persisting.
    id: str | None = None
    food_item_id: str | None = None
    raw_text: str = ""
    name: str
    qty: float
    unit: str
    grams_equivalent: float | None = None
    kcal: float = 0
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    confidence: Literal["high", "medium", "low"] = "low"
    source: Literal["seed", "usda", "llm", "user", "unresolved"] = "user"
    user_edited: bool = False

    model_config = {"from_attributes": True}


class MealPatchRequest(BaseModel):
    meal_name: str | None = None
    is_cheat_meal: bool | None = None
    consumed_at_time: time | None = None
    ingredients: list[MealIngredientItem] | None = None
    prepared_total_g: float | None = None
    consumed_g: float | None = None


class NutritionLogWithIngredients(BaseModel):
    id: str
    date: Date
    meal_type: str
    meal_name: str | None
    description: str
    consumed_at_time: time | None
    total_kcal: float | None
    total_protein_g: float | None
    total_carbs_g: float | None
    total_fat_g: float | None
    total_fiber_g: float | None
    prepared_total_g: float | None = None
    consumed_g: float | None = None
    is_cheat_meal: bool
    is_skipped: bool = False
    notes: str | None
    status: str
    ingredients: list[MealIngredientItem] = []

    model_config = {"from_attributes": True}


class NutritionResponse(BaseModel):
    id: str
    user_id: str
    date: Date
    meal_type: str
    description: str
    meal_name: str | None = None
    consumed_at_time: time | None = None
    total_kcal: float | None = None
    total_protein_g: float | None = None
    total_carbs_g: float | None = None
    total_fat_g: float | None = None
    total_fiber_g: float | None = None
    water_ml: int | None
    is_cheat_meal: bool
    is_skipped: bool = False
    notes: str | None
    source_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
