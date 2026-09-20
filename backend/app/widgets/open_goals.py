import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.aggregation import list_open_goals

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "open_goals", user_id)
    return {"goals": await list_open_goals(db, user_id)}
