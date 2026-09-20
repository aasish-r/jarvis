import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.aggregation import list_momentum

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "momentum", user_id)
    return {"goals": await list_momentum(db, user_id)}
