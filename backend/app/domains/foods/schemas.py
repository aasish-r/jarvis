from pydantic import BaseModel


class FoodItemResponse(BaseModel):
    id: str
    name: str
    aliases: list[str]
    serving_weight_g: float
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
