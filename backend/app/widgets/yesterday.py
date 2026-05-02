import logging

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "yesterday", user_id)
    yesterday = date.today() - timedelta(days=1)
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == yesterday,
        )
    )
    entry = result.scalar_one_or_none()
    if entry is None:
        return {"entry": None}
    return {"entry": {"text": entry.content, "date": str(entry.date)}}
