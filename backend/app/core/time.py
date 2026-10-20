"""The user-local clock contract (ADR-0008).

Resolve the user's day and instants through these entries and nothing else:
``today``, ``now``, ``day_bounds``, ``week_bounds``, ``user_tz``, and
``to_local``. Server-local ``date.today()`` and UTC ``datetime.now(UTC).date()``
are not the user's day and must never bucket data. Auth tokens and audit
timestamps stay UTC. ``user_tz`` is public because turning a local wall-clock
into a UTC instant (or back) needs the zone, not just the day. ``to_local`` is
the read-side counterpart: any read that asks which local hour, weekday or date
a stored instant falls in converts here first.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import User

__all__ = [
    "day_bounds",
    "local_day_window_utc",
    "now",
    "to_local",
    "to_naive_utc",
    "today",
    "user_tz",
    "week_bounds",
]


async def user_tz(db: AsyncSession, user_id: str) -> ZoneInfo:
    """Read the user's IANA tz from the database on every call (no caching, per D-06)."""
    tz_name = (await db.execute(select(User.timezone).where(User.id == user_id))).scalar_one()
    return ZoneInfo(tz_name)


def to_local(dt: datetime, tz: ZoneInfo) -> datetime:
    """Convert a stored instant to the user's local wall clock (read boundary).

    Stored timestamps are UTC and the database dialect hands them back
    timezone-less on SQLite and Postgres, so a naive value is already UTC and
    only needs the zone attached. Anything that asks "which local hour,
    weekday or date is this?" converts here first, then reads the field.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).astimezone(tz)
    return dt.astimezone(tz)


def to_naive_utc(dt: datetime) -> datetime:
    """Normalize an instant to the naive-UTC shape the schema stores.

    SQLAlchemy hands back timezone-less values on SQLite and Postgres alike, so
    a naive value is treated as UTC and a tz-aware one is converted first.
    """
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


def local_day_window_utc(tz: ZoneInfo, d: date) -> tuple[datetime, datetime]:
    """Half-open ``[start, end)`` naive-UTC instants bracketing local day ``d``."""
    start, end = _local_window(tz, d, 1)
    return to_naive_utc(start), to_naive_utc(end)


def _local_window(tz: ZoneInfo, start: date, days: int) -> tuple[datetime, datetime]:
    """Return the tz-aware UTC instants bracketing ``days`` user-local days from ``start``."""
    local_start = datetime.combine(start, time(0, 0, 0), tzinfo=tz)
    local_end = local_start + timedelta(days=days)
    return (local_start.astimezone(UTC), local_end.astimezone(UTC))


async def today(db: AsyncSession, user_id: str) -> date:
    """Return the current local date for the given user."""
    return (await now(db, user_id)).date()


async def now(db: AsyncSession, user_id: str) -> datetime:
    """Return the current local datetime for the given user (tz-aware)."""
    tz = await user_tz(db, user_id)
    return datetime.now(UTC).astimezone(tz)


async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]:
    """Return the (start_utc, end_utc) tz-aware UTC instants bracketing local day ``d``."""
    return _local_window(await user_tz(db, user_id), d, 1)


def week_span(d: date) -> tuple[date, date]:
    """Return the Monday-anchored local dates ``(start, end)`` of the week containing ``d``.

    The date-level counterpart of :func:`week_bounds`, sharing its Monday anchor
    (ISO 8601, ``weekday() == 0``): a caller working in local dates (a Task
    Filter window) and one working in UTC instants agree on which week is "this
    week".
    """
    monday = d - timedelta(days=d.weekday())
    return monday, monday + timedelta(days=7)


async def week_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]:
    """Return Monday-anchored 7-day UTC window for the week containing ``d`` in user tz (D-29).

    Monday-anchored per ISO 8601 (``weekday() == 0`` is Monday).
    """
    start, _ = week_span(d)
    return _local_window(await user_tz(db, user_id), start, 7)
