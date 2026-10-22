import logging
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user, get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.domains.journal.schemas import (
    ExtractResponse,
    JournalDatesResponse,
    JournalEntryResponse,
    JournalSave,
    JournalSaveResponse,
)
from app.domains.journal.service import (
    extraction_lock,
    get_entry,
    list_entry_dates,
    list_recent,
    rebuild_extraction,
    upsert_entry,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/journal", tags=["journal"])


@router.put("/{entry_date}", response_model=JournalSaveResponse)
async def save_entry_route(
    entry_date: Date,
    req: JournalSave,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    # The write accepts a user JWT OR a paired wellbeing device token (ADR-0029),
    # resolving to the same User. This is the route the #138 no-loss Android
    # fallback calls (`PUT /api/journal/{date}`) with its device token; reads
    # below stay JWT-only so the device credential's blast radius is one write.
    entry = await upsert_entry(db, current_user.id, entry_date, req.text)
    await db.commit()
    return JournalSaveResponse(input_source_id=entry.id, saved_at=entry.updated_at)


@router.post("/{entry_date}/extract", response_model=ExtractResponse)
async def extract_entry_route(
    entry_date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Capture the id: a rebuild failure rolls the session back, which expires
    # the ORM objects, and reading `current_user.id` afterwards would lazy-load
    # outside the greenlet context.
    user_id = current_user.id
    entry = await get_entry(db, user_id, entry_date)
    if not entry:
        logger.info("Journal entry not found date=%s user=%s", entry_date, user_id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")

    # Manual rebuild: deterministic, so the per-entry extraction lock keeps it
    # from racing the debounced job or the nightly sweep for the same entry.
    async with extraction_lock(user_id, entry_date):
        try:
            count = await rebuild_extraction(db, user_id, entry)
        except Exception:
            # Roll the clear + replay back: a failed rebuild must not cost the
            # user the rows it had already removed. Record the failure instead.
            logger.warning(
                "Journal rebuild failed, rolling back date=%s user=%s",
                entry_date,
                user_id,
                exc_info=True,
            )
            await db.rollback()
            failed = await get_entry(db, user_id, entry_date)
            if failed is not None:
                failed.extraction_status = "failed"
                await db.commit()
            raise
        await db.commit()
    return ExtractResponse(suggestion_count=count)


@router.get("/recent", response_model=list[JournalEntryResponse])
async def list_recent_route(
    days: int = Query(default=7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entries = await list_recent(db, current_user.id, days)
    return [
        JournalEntryResponse(
            input_source_id=e.id,
            text=e.content,
            date=e.date,
            extraction_status=e.extraction_status,
            saved_at=e.updated_at,
        )
        for e in entries
    ]


@router.get("/dates", response_model=JournalDatesResponse)
async def list_entry_dates_route(
    from_date: Date = Query(...),
    to_date: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    dates = await list_entry_dates(db, current_user.id, from_date, to_date)
    return JournalDatesResponse(dates=dates)


@router.get("/{entry_date}", response_model=JournalEntryResponse)
async def get_entry_route(
    entry_date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await get_entry(db, current_user.id, entry_date)
    if not entry:
        logger.info("Journal entry not found date=%s user=%s", entry_date, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    return JournalEntryResponse(
        input_source_id=entry.id,
        text=entry.content,
        date=entry.date,
        extraction_status=entry.extraction_status,
        saved_at=entry.updated_at,
    )
