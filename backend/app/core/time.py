"""Canonical user-tz helpers. All v2.0a code paths that bucket by 'today' MUST use these — not date.today() (server-local) or datetime.now(UTC).date() (UTC). Auth tokens and audit timestamps stay UTC."""  # noqa: E501

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import User


async def _user_tz(db: AsyncSession, user_id: str) -> ZoneInfo:
    """Read the user's IANA tz from the database on every call (no caching, per D-06)."""
    tz_name = (await db.execute(select(User.timezone).where(User.id == user_id))).scalar_one()
    return ZoneInfo(tz_name)


async def today(db: AsyncSession, user_id: str) -> date:
    """Return the current local date for the given user."""
    tz = await _user_tz(db, user_id)
    return datetime.now(UTC).astimezone(tz).date()


async def now(db: AsyncSession, user_id: str) -> datetime:
    """Return the current local datetime for the given user (tz-aware)."""
    tz = await _user_tz(db, user_id)
    return datetime.now(UTC).astimezone(tz)


async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]:
    """Return the (start_utc, end_utc) tz-aware UTC instants bracketing the user's local day `d`."""
    tz = await _user_tz(db, user_id)
    local_start = datetime.combine(d, time(0, 0, 0), tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    return (local_start.astimezone(UTC), local_end.astimezone(UTC))


async def week_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]:
    """Return Monday-anchored 7-day UTC window for the week containing `d` in user tz (D-29).

    Returns (monday_00:00_utc, next_monday_00:00_utc) as tz-aware UTC datetimes.
    Monday-anchored per ISO 8601 (weekday() == 0 is Monday).
    """
    tz = await _user_tz(db, user_id)
    monday = d - timedelta(days=d.weekday())
    local_start = datetime.combine(monday, time(0, 0, 0), tzinfo=tz)
    local_end = local_start + timedelta(days=7)
    return (local_start.astimezone(UTC), local_end.astimezone(UTC))
