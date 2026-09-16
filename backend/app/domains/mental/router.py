import logging
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.mental.coach_service import get_focus_coach
from app.domains.mental.schemas import (
    FocusCoachResponse,
    FocusDashboardResponse,
    FocusHabitCreate,
    FocusHabitResponse,
    FocusHabitUpdate,
    FocusOverviewResponse,
    MentalFitnessLogCreate,
    MentalFitnessLogResponse,
    MentalFitnessLogUpdate,
)
from app.domains.mental.service import (
    complete_focus_habit,
    create_focus_habit,
    create_mental_log,
    delete_focus_habit,
    delete_focus_habit_completion,
    delete_mental_log,
    get_focus_dashboard,
    get_focus_habit,
    get_focus_overview,
    get_mental_log,
    list_focus_habits,
    list_mental_logs,
    update_focus_habit,
    update_mental_log,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mental", tags=["mental"])


@router.get("/logs", response_model=list[MentalFitnessLogResponse])
async def list_mental_logs_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logs = await list_mental_logs(db, current_user.id)
    return [MentalFitnessLogResponse.model_validate(log) for log in logs]


@router.post("/logs", response_model=MentalFitnessLogResponse)
async def create_mental_log_route(
    req: MentalFitnessLogCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await create_mental_log(db, current_user.id, req.model_dump(exclude_unset=True))
    await db.commit()
    return MentalFitnessLogResponse.model_validate(log)


@router.get("/logs/{log_id}", response_model=MentalFitnessLogResponse)
async def get_mental_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    return MentalFitnessLogResponse.model_validate(log)


@router.patch("/logs/{log_id}", response_model=MentalFitnessLogResponse)
async def update_mental_log_route(
    log_id: str,
    req: MentalFitnessLogUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    updated = await update_mental_log(db, log, req.model_dump(exclude_unset=True))
    await db.commit()
    return MentalFitnessLogResponse.model_validate(updated)


@router.delete("/logs/{log_id}")
async def delete_mental_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    await delete_mental_log(db, log)
    await db.commit()
    return {"ok": True}


@router.get("/focus-habits", response_model=list[FocusHabitResponse])
async def list_focus_habits_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    habits = await list_focus_habits(db, current_user.id)
    return [FocusHabitResponse.model_validate(habit) for habit in habits]


@router.post("/focus-habits", response_model=FocusHabitResponse)
async def create_focus_habit_route(
    req: FocusHabitCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    habit = await create_focus_habit(db, current_user.id, req.model_dump(exclude_unset=True))
    await db.commit()
    return FocusHabitResponse.model_validate(habit)


@router.patch("/focus-habits/{habit_id}", response_model=FocusHabitResponse)
async def update_focus_habit_route(
    habit_id: str,
    req: FocusHabitUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    habit = await get_focus_habit(db, current_user.id, habit_id)
    if not habit:
        logger.info("Focus habit not found id=%s user=%s", habit_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Focus habit not found")
    updated = await update_focus_habit(db, habit, req.model_dump(exclude_unset=True))
    await db.commit()
    return FocusHabitResponse.model_validate(updated)


@router.delete("/focus-habits/{habit_id}")
async def delete_focus_habit_route(
    habit_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    habit = await get_focus_habit(db, current_user.id, habit_id)
    if not habit:
        logger.info("Focus habit not found id=%s user=%s", habit_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Focus habit not found")
    await delete_focus_habit(db, habit)
    await db.commit()
    return {"ok": True}


@router.put("/focus-habits/{habit_id}/completion")
async def complete_focus_habit_route(
    habit_id: str,
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    completion = await complete_focus_habit(db, current_user.id, habit_id, date)
    if completion is None:
        logger.info("Focus habit not found id=%s user=%s", habit_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Focus habit not found")
    await db.commit()
    return {"ok": True}


@router.delete("/focus-habits/{habit_id}/completion")
async def delete_focus_habit_completion_route(
    habit_id: str,
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await delete_focus_habit_completion(db, current_user.id, habit_id, date)
    await db.commit()
    return {"ok": True}


@router.get("/focus-dashboard", response_model=FocusDashboardResponse)
async def focus_dashboard_route(
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_dashboard(db, current_user.id, date)


@router.get("/focus-coach", response_model=FocusCoachResponse)
async def focus_coach_route(
    weeks: int = Query(default=2, ge=1, le=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_coach(db, current_user.id, weeks=weeks)


@router.get("/focus-overview", response_model=FocusOverviewResponse)
async def focus_overview_route(
    date: Date,
    weeks: int = Query(default=2, ge=1, le=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_overview(db, current_user.id, date, weeks=weeks)
