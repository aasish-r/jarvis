"""Planner domain router — slot CRUD + compute_day endpoint (D-28).

Mounts at /api/planner. All endpoints require JWT auth.
"""

import logging
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today
from app.domains.planner.compute_day import compute_day
from app.domains.planner.schemas import (
    DayPlan,
    SlotCreateRequest,
    SlotUpdateRequest,
    TimeBlockOut,
)
from app.domains.planner.service import cancel_slot, create_slot, get_slot, update_slot

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/planner", tags=["planner"])


@router.get("/day", response_model=DayPlan)
async def get_day_plan(
    date: str | None = Query(default=None, description="YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the full DayPlan for the given date (or user's today if omitted)."""
    if date is not None:
        try:
            d = date_type.fromisoformat(date)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD.",
            ) from e
    else:
        d = await today(db, current_user.id)

    return await compute_day(db, current_user.id, d)


@router.post("/slots", response_model=TimeBlockOut)
async def create_slot_route(
    req: SlotCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await create_slot(db, current_user.id, req.model_dump())
    return TimeBlockOut.model_validate(block)


@router.patch("/slots/{slot_id}", response_model=TimeBlockOut)
async def update_slot_route(
    slot_id: str,
    req: SlotUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    data = req.model_dump(exclude_unset=True)
    updated = await update_slot(db, current_user.id, block, data)
    return TimeBlockOut.model_validate(updated)


@router.delete("/slots/{slot_id}")
async def cancel_slot_route(
    slot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, slot_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    await cancel_slot(db, current_user.id, block)
    return {"ok": True}
