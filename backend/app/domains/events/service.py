from sqlalchemy.ext.asyncio import AsyncSession

from app.core.owner_scoped import OwnerScopedResource
from app.domains.events.models import GenericEvent

_events = OwnerScopedResource(GenericEvent, label="Event")


async def list_events(db: AsyncSession, user_id: str) -> list[GenericEvent]:
    return await _events.list(db, user_id)


async def get_event(db: AsyncSession, user_id: str, event_id: str) -> GenericEvent | None:
    return await _events.get(db, user_id, event_id)


async def create_event(db: AsyncSession, user_id: str, data: dict) -> GenericEvent:
    return await _events.create(db, user_id, data)


async def update_event(db: AsyncSession, event: GenericEvent, data: dict) -> GenericEvent:
    return await _events.update(db, event, data)


async def delete_event(db: AsyncSession, event: GenericEvent) -> None:
    await _events.delete(db, event)
