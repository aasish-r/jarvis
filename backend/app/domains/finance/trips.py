"""Home city and trips, derived from the ledger's places (#361).

A trip is a derived Tag, never a record: ``recompute`` reads the owner's rows,
finds runs of days spent away from the home city and writes ``<city>-trip`` onto
the rows inside each run. It is idempotent and honours the owner:

- a ``user_edited`` row is never touched;
- a row whose trip tag the owner removed (``trip_opt_out``) never gets it back;
- writes go through ``service.update_transaction(..., owner_edit=False)``.

Home is the owner's ``home_city`` setting, else the city of most of their posted
expenses in the last 90 days (toll plazas do not count: they are on the way).
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import places
from app.domains.finance.models import (
    MAX_TAGS,
    SPENDING_DIRECTIONS,
    FinanceSettings,
    FinanceTransaction,
)

HOME_WINDOW_DAYS = 90
MAX_GAP_DAYS = 1  # days without away-spend that do not break a trip

TRIP_TAG = re.compile(r"-trip(?:-[a-z]{3}-\d{4}(?:-\d+)?)?$")
_TOLL = re.compile(r"toll|fastag|plaza", re.IGNORECASE)
_HOTEL = re.compile(
    r"hotel|resort|agoda|oyo|airbnb|booking\.com|treebo|fabhotels|lodge|homestay|hostel",
    re.IGNORECASE,
)
_TRAVEL = re.compile(
    r"toll|fastag|plaza|fuel|petrol|diesel|\bhp\b|indian\s*oil|bharat\s*petroleum|"
    r"flight|airline|airways|indigo|air\s*india|vistara|akasa|spicejet|irctc|railway|"
    r"redbus|abhibus|hotel|resort|agoda|oyo|airbnb|booking\.com|makemytrip|goibibo",
    re.IGNORECASE,
)


def is_trip_tag(tag: str) -> bool:
    return bool(TRIP_TAG.search(tag))


def _text(row: FinanceTransaction) -> str:
    return " ".join(filter(None, (row.merchant, row.title, row.counterparty, row.note)))


def is_toll(row: FinanceTransaction) -> bool:
    return bool(_TOLL.search(_text(row)))


def is_hotel(row: FinanceTransaction) -> bool:
    return bool(_HOTEL.search(_text(row)))


def is_travel(row: FinanceTransaction) -> bool:
    return bool(_TRAVEL.search(_text(row)))


def _city(row: FinanceTransaction) -> str | None:
    return places.canonical_city(row.place) or (row.place.strip() if row.place else None) or None


def _key(city: str | None) -> str | None:
    return city.strip().lower() if city and city.strip() else None


def _counts(row: FinanceTransaction) -> bool:
    return row.status == "posted" and row.deleted_at is None


def infer_home_city(rows: list[FinanceTransaction], as_of: date) -> str | None:
    """The city of most posted expenses in the last 90 days (ties: the older name)."""
    since = as_of - timedelta(days=HOME_WINDOW_DAYS)
    counts: Counter[str] = Counter()
    for row in rows:
        city = _city(row)
        if (
            city
            and _counts(row)
            and row.direction == "expense"
            and since <= row.occurred_on <= as_of
            and not is_toll(row)
        ):
            counts[city] += 1
    if not counts:
        return None
    return min(counts.items(), key=lambda item: (-item[1], item[0]))[0]


async def _load(db: AsyncSession, user_id: str) -> list[FinanceTransaction]:
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id, FinanceTransaction.deleted_at.is_(None)
        )
    )
    return list(result.scalars().all())


async def _override(db: AsyncSession, user_id: str) -> str | None:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    settings = result.scalar_one_or_none()
    return settings.home_city if settings is not None else None


async def inferred_home_city(db: AsyncSession, user_id: str, as_of: date) -> str | None:
    return infer_home_city(await _load(db, user_id), as_of)


@dataclass
class Trip:
    start: date
    end: date
    city: str
    name: str = ""


def _away(row: FinanceTransaction, home: str) -> bool:
    city = _key(_city(row))
    return city is not None and city != _key(home)


def plan_trips(rows: list[FinanceTransaction], home: str) -> list[Trip]:
    """The trips in ``rows`` away from ``home``, oldest first, named and disambiguated."""
    spend = [row for row in rows if _counts(row) and row.direction == "expense"]
    away_rows = [row for row in spend if _away(row, home)]
    days: set[date] = set()
    for row in away_rows:
        days.add(row.occurred_on)
        if is_hotel(row):
            days.add(row.occurred_on + timedelta(days=1))  # the overnight
    clusters: list[list[date]] = []
    for day in sorted(days):
        if clusters and (day - clusters[-1][-1]).days <= MAX_GAP_DAYS + 1:
            clusters[-1].append(day)
        else:
            clusters.append([day])
    trips: list[Trip] = []
    for cluster in clusters:
        start, end = cluster[0], cluster[-1]
        if (end - start).days < 1:
            continue  # a single away day (and no hotel night) is an outing, not a trip
        inside = [row for row in away_rows if start <= row.occurred_on <= end]
        destination = [row for row in inside if not is_toll(row)] or inside
        tally: Counter[str] = Counter(_city(row) or "" for row in destination)
        city = min(tally.items(), key=lambda item: (-item[1], item[0]))[0]
        trips.append(Trip(start=start, end=end, city=city))
    seen: Counter[str] = Counter()
    used: set[str] = set()
    for trip in trips:
        base = f"{places.trip_name(trip.city)}-trip"
        name = base
        if seen[base]:
            name = f"{base}-{calendar.month_abbr[trip.start.month].lower()}-{trip.start.year}"
            n = 1
            while name in used:
                n += 1
                name = (
                    f"{base}-{calendar.month_abbr[trip.start.month].lower()}-{trip.start.year}-{n}"
                )
        seen[base] += 1
        used.add(name)
        trip.name = name
    return trips


def _wanted_tag(row: FinanceTransaction, trips: list[Trip], home: str) -> str | None:
    if not _counts(row) or row.direction not in SPENDING_DIRECTIONS:
        return None
    for trip in trips:
        in_window = trip.start <= row.occurred_on <= trip.end
        if in_window and (_away(row, home) or (is_travel(row) and _key(_city(row)) != _key(home))):
            return trip.name
    return None


async def recompute(db: AsyncSession, user_id: str, as_of: date) -> int:
    """Re-derive every trip tag for the owner; returns how many rows changed.

    Runs over all of the owner's rows, so it is also the one-time backfill for rows
    that were booked before trips existed. Safe to call as often as rows change.
    """
    from app.domains.finance import service  # late: service calls this module too

    rows = await _load(db, user_id)
    override = await _override(db, user_id)
    home = places.canonical_city(override) or override or infer_home_city(rows, as_of)
    trips = plan_trips(rows, home) if home else []
    changed = 0
    for row in rows:
        if row.user_edited or row.trip_opt_out:
            continue
        current = list(row.tags or [])
        wanted = _wanted_tag(row, trips, home) if home else None
        kept = [tag for tag in current if not is_trip_tag(tag)]
        new = kept + [wanted] if wanted else kept
        if wanted and len(kept) >= MAX_TAGS:
            new = kept  # a full row keeps the owner's eight
        if new == current:
            continue
        await service.update_transaction(
            db, user_id, row, {"tags": new}, owner_edit=False, retrip=False
        )
        changed += 1
    return changed
