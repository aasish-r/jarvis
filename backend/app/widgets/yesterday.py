import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource
from app.core.time import today

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "yesterday", user_id)
    today_d = await today(db, user_id)
    yesterday = today_d - timedelta(days=1)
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
