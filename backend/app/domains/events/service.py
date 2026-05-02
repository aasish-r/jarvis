import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.events.models import GenericEvent

logger = logging.getLogger(__name__)


async def list_events(db: AsyncSession, user_id: str) -> list[GenericEvent]:
    result = await db.execute(select(GenericEvent).where(GenericEvent.user_id == user_id))
    events = list(result.scalars().all())
    logger.debug("Listed events user=%s count=%d", user_id, len(events))
    return events


async def get_event(db: AsyncSession, user_id: str, event_id: str) -> GenericEvent | None:
    result = await db.execute(
        select(GenericEvent).where(GenericEvent.id == event_id, GenericEvent.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_event(db: AsyncSession, user_id: str, data: dict) -> GenericEvent:
    event = GenericEvent(user_id=user_id, **data)
    db.add(event)
    await db.flush()
    logger.info("Event created id=%s user=%s", event.id, user_id)
    return event


async def update_event(db: AsyncSession, event: GenericEvent, data: dict) -> GenericEvent:
    for key, value in data.items():
        setattr(event, key, value)
    await db.flush()
    await db.refresh(event)
    logger.info("Event updated id=%s user=%s", event.id, event.user_id)
    return event


async def delete_event(db: AsyncSession, event: GenericEvent) -> None:
    logger.info("Event deleted id=%s user=%s", event.id, event.user_id)
    await db.delete(event)
    await db.flush()
