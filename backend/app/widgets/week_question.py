from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.weekly_summaries.models import WeeklySummary


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    summary = result.scalar_one_or_none()
    if summary is None:
        return {"question": "What are you carrying from this week?"}
    return {"question": summary.reflection_question}
