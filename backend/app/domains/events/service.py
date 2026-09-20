from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource
from app.core.owner_scoped import OwnerScopedResource
from app.domains.events.models import GenericEvent

events = OwnerScopedResource(GenericEvent, label="Event", effect=EffectResource.events)


async def create_event(db: AsyncSession, user_id: str, data: dict) -> GenericEvent:
    return await events.create(db, user_id, data)
