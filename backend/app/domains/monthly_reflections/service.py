from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.monthly_reflections.models import MonthlyReflection


async def get_by_month(
    db: AsyncSession, user_id: str, month_start: date
) -> MonthlyReflection | None:
    return await db.scalar(
        select(MonthlyReflection).where(
            MonthlyReflection.user_id == user_id,
            MonthlyReflection.month_start == month_start,
        )
    )


async def list_history(db: AsyncSession, user_id: str) -> list[MonthlyReflection]:
    return list(
        (
            await db.scalars(
                select(MonthlyReflection)
                .where(MonthlyReflection.user_id == user_id)
                .order_by(MonthlyReflection.month_start.desc())
            )
        ).all()
    )
