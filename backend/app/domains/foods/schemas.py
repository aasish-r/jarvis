from datetime import datetime

from pydantic import BaseModel, Field


class FoodItemResponse(BaseModel):
    id: str
    name: str
    aliases: list[str]
    serving_weight_g: float | None
    kcal_per_100g: float
    protein_g_per_100g: float | None
    carbs_g_per_100g: float | None
    fat_g_per_100g: float | None
    fiber_g_per_100g: float | None
    source: str
    confidence: str
    created_by: str | None

    model_config = {"from_attributes": True}


class FoodSearchResponse(BaseModel):
    items: list[FoodItemResponse]


class UserCorrectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kcal_per_100g: float = Field(ge=0)
    protein_g_per_100g: float | None = Field(default=None, ge=0)
    carbs_g_per_100g: float | None = Field(default=None, ge=0)
    fat_g_per_100g: float | None = Field(default=None, ge=0)
    fiber_g_per_100g: float | None = Field(default=None, ge=0)


class UnitConversionCreate(BaseModel):
    food_name: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=50)
    qty: float = Field(gt=0)
    grams_total: float = Field(gt=0)


class UnitConversionResponse(BaseModel):
    id: str
    food_name: str
    unit: str
    grams_per_unit: float
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
