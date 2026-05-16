from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.foods.schemas import FoodItemResponse, FoodSearchResponse
from app.domains.foods.service import search_foods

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
