import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.events.schemas import GenericEventCreate, GenericEventResponse, GenericEventUpdate
from app.domains.events.service import (
    create_event,
    delete_event,
    get_event,
    list_events,
    update_event,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[GenericEventResponse])
async def list_events_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    events = await list_events(db, current_user.id)
    return [GenericEventResponse.model_validate(event) for event in events]


@router.post("", response_model=GenericEventResponse)
async def create_event_route(
    req: GenericEventCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await create_event(db, current_user.id, req.model_dump(exclude_unset=True))
    return GenericEventResponse.model_validate(event)


@router.get("/{event_id}", response_model=GenericEventResponse)
async def get_event_route(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await get_event(db, current_user.id, event_id)
    if not event:
        logger.info("Event not found id=%s user=%s", event_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return GenericEventResponse.model_validate(event)


@router.patch("/{event_id}", response_model=GenericEventResponse)
async def update_event_route(
    event_id: str,
    req: GenericEventUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await get_event(db, current_user.id, event_id)
    if not event:
        logger.info("Event not found id=%s user=%s", event_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    updated = await update_event(db, event, req.model_dump(exclude_unset=True))
    return GenericEventResponse.model_validate(updated)


@router.delete("/{event_id}")
async def delete_event_route(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await get_event(db, current_user.id, event_id)
    if not event:
        logger.info("Event not found id=%s user=%s", event_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    await delete_event(db, event)
    return {"ok": True}
