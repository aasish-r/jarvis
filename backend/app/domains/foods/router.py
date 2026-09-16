from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.foods.schemas import (
    FoodItemResponse,
    FoodSearchResponse,
    UnitConversionCreate,
    UnitConversionResponse,
    UserCorrectionRequest,
)
from app.domains.foods.service import (
    list_unit_conversions,
    search_foods,
    upsert_unit_conversion,
    upsert_user_correction,
)

router = APIRouter(prefix="/api/fitness/foods", tags=["foods"])


@router.get("/search", response_model=FoodSearchResponse)
async def search_foods_route(
    q: str = Query(..., min_length=1),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await search_foods(db, current_user.id, q, limit=limit)
    return FoodSearchResponse(items=[FoodItemResponse.model_validate(r) for r in rows])


@router.post("/user-correction", response_model=FoodItemResponse)
async def upsert_user_correction_route(
    payload: UserCorrectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    food = await upsert_user_correction(
        db,
        current_user.id,
        payload.name,
        payload.kcal_per_100g,
        payload.protein_g_per_100g,
        payload.carbs_g_per_100g,
        payload.fat_g_per_100g,
        payload.fiber_g_per_100g,
    )
    await db.commit()
    return FoodItemResponse.model_validate(food)


@router.post("/unit-conversions", response_model=UnitConversionResponse)
async def create_unit_conversion_route(
    payload: UnitConversionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await upsert_unit_conversion(
        db,
        current_user.id,
        payload.food_name,
        payload.unit,
        payload.qty,
        payload.grams_total,
    )
    await db.commit()
    return UnitConversionResponse.model_validate(conv)


@router.get("/unit-conversions")
async def list_unit_conversions_route(
    food_name: str = Query(..., min_length=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversions = await list_unit_conversions(db, current_user.id, food_name)
    return {"conversions": [UnitConversionResponse.model_validate(c) for c in conversions]}
