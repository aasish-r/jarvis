"""The Day card's read: everything logged on one day, and its week strip (#581).

``build_day`` answers ``GET /api/health/page/day``. The week strip is the 7 days
ending on ``today - 7k`` (k = whole weeks between the day and today), so paging
by a week keeps the current week ending today.
"""

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.health_page.contract import DayPill, HealthDayResponse, PageScope

WEEK_DAYS = 7


def week_of(day: date, today: date) -> list[date]:
    """The 7 strip days containing ``day``; the newest is ``today`` minus whole weeks."""
    end = today - timedelta(days=WEEK_DAYS * ((today - day).days // WEEK_DAYS))
    return [end - timedelta(days=offset) for offset in range(WEEK_DAYS - 1, -1, -1)]


async def build_day(db: AsyncSession, scope: PageScope, day: date) -> HealthDayResponse:
    week = week_of(day, scope.today)
    return HealthDayResponse(
        owner_id=scope.owner_id,
        date=day,
        today=scope.today,
        week=[DayPill(date=d) for d in week],
    )
