"""HTTP surface for the timetable, mounted at ``/api/timetable`` (#195, #196).

Reads return the current structure (declared, or the seeded draft), the
free-block arithmetic and the dated exceptions. Writes are the idempotent seed,
the one correction pass and the exception CRUD; all declare the `timetable`
Effect. No capability is registered here — ``coaching.*`` capabilities are
#176's file.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as user_today
from app.domains.timetable import schedule, service
from app.domains.timetable.models import RoutineWindow, TimetableException
from app.domains.timetable.schemas import (
    FreeBlockResponse,
    FreeBlocksResponse,
    FreeDayResponse,
    RoutineWindowOut,
    SeedResponse,
    TimetableExceptionIn,
    TimetableExceptionOut,
    TimetableExceptionPatch,
    TimetableReplace,
    TimetableResponse,
)

router = APIRouter(prefix="/api/timetable", tags=["timetable"])


def _window_out(row: RoutineWindow) -> RoutineWindowOut:
    return RoutineWindowOut(
        id=row.id,
        kind=row.kind,
        source=row.source,
        weekdays=list(schedule.weekdays_from_mask(row.weekdays)),
        start_time=row.start_time,
        duration_minutes=row.duration_minutes,
    )


def _exception_out(row: TimetableException) -> TimetableExceptionOut:
    return TimetableExceptionOut(
        id=row.id,
        starts_on=row.starts_on,
        ends_on=row.ends_on,
        kind=row.kind,
        note=row.note,
    )


def _timetable_out(view: service.TimetableView) -> TimetableResponse:
    return TimetableResponse(
        status=view.status,
        windows=[_window_out(row) for row in view.windows],
    )


def _unprocessable(error: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(error))


@router.get("", response_model=TimetableResponse)
async def get_timetable_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The user's windows: none yet, the seeded draft, or the declared set."""
    return _timetable_out(await service.get_timetable(db, current_user.id))


@router.post("/seed", response_model=SeedResponse)
async def seed_timetable_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Seed the first draft from sleep inference; idempotent, never fabricating."""
    result = await service.seed_timetable(db, current_user.id)
    return SeedResponse(
        seeded=result.seeded,
        reason=result.reason,
        timetable=_timetable_out(result.timetable),
    )


@router.put("", response_model=TimetableResponse)
async def replace_timetable_route(
    payload: TimetableReplace,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The one short correction pass: replace the whole declared set."""
    try:
        view = await service.replace_timetable(db, current_user.id, payload.windows)
    except ValueError as error:
        raise _unprocessable(error) from None
    return _timetable_out(view)


@router.get("/free", response_model=FreeBlocksResponse)
async def free_blocks_route(
    start: date | None = None,
    days: int = Query(default=schedule.DEFAULT_FREE_DAYS, ge=1, le=schedule.MAX_FREE_DAYS),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Free intervals per local day, degrading honestly when the calendar is unknown."""
    try:
        result = await service.free_blocks(
            db,
            current_user.id,
            start or await user_today(db, current_user.id),
            days=days,
        )
    except ValueError as error:
        raise _unprocessable(error) from None
    return FreeBlocksResponse(
        timezone=result.timezone,
        min_block_minutes=result.min_block_minutes,
        days=[
            FreeDayResponse(
                local_date=day.local_date,
                status=day.status,
                calendar_status=day.calendar_status,
                declared_minutes=day.declared_minutes,
                busy_minutes=day.busy_minutes,
                exception=day.exception,
                free=[
                    FreeBlockResponse(
                        starts_at=block.starts_at,
                        ends_at=block.ends_at,
                        minutes=block.minutes,
                    )
                    for block in day.free
                ],
            )
            for day in result.days
        ],
    )


# --- Exceptions (#196) -------------------------------------------------------


@router.get("/exceptions", response_model=list[TimetableExceptionOut])
async def list_exceptions_route(
    on: date | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The user's dated exceptions, whole ranges; ``?on=`` narrows to one day."""
    rows = await service.list_exceptions(db, current_user.id, on=on)
    return [_exception_out(row) for row in rows]


@router.post("/exceptions", response_model=TimetableExceptionOut, status_code=201)
async def add_exception_route(
    payload: TimetableExceptionIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Record a holiday/travel/sick/other range; the declared windows pause."""
    try:
        row = await service.add_exception(
            db,
            current_user.id,
            starts_on=payload.starts_on,
            ends_on=payload.ends_on,
            kind=payload.kind,
            note=payload.note,
        )
    except ValueError as error:
        raise _unprocessable(error) from None
    return _exception_out(row)


@router.patch("/exceptions/{exception_id}", response_model=TimetableExceptionOut)
async def update_exception_route(
    exception_id: str,
    payload: TimetableExceptionPatch,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Edit one exception; the merged range is validated again."""
    changes = payload.model_dump(exclude_unset=True)
    try:
        row = await service.update_exception(db, current_user.id, exception_id, changes)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise _unprocessable(error) from None
    return _exception_out(row)


@router.delete("/exceptions/{exception_id}", status_code=204)
async def delete_exception_route(
    exception_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove an exception so the declared structure applies again."""
    try:
        await service.delete_exception(db, current_user.id, exception_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return Response(status_code=204)
