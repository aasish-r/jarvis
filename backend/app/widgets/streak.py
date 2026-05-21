import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource
from app.core.time import today

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "streak", user_id)
    today_d = await today(db, user_id)
    four_weeks_ago = today_d - timedelta(days=28)

    result = await db.execute(
        select(InputSource.date)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= four_weeks_ago,
        )
        .distinct()
    )
    dates_with_entries = {row[0] for row in result.all()}

    return {
        "days_logged": len(dates_with_entries),
        "total_days": 28,
    }
