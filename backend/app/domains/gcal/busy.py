"""Pure busy/free bucketing for the cached calendar rollup (#169).

Turns the normalized event dicts ``gcal.client.normalize_events_response``
produces into per-user-local-day busy intervals. No database and no network
live here — persistence and the Google boundary stay in ``service.py`` /
``client.py`` so the arithmetic is unit-testable on its own.

Representation contract:

  - Event instants arrive tz-aware (Google emits RFC3339 offsets) and are
    normalized to naive UTC for storage, matching the rest of the schema.
  - Day buckets are user-local dates. An interval that crosses local midnight
    is clipped and emitted once per day it touches, so a stored interval never
    crosses its ``local_date``.
  - All-day events use Google's exclusive ``end.date``: an all-day event
    ``start=2026-05-22, end=2026-05-24`` (end exclusive) is busy on 05-22 and
    05-23, and its interval covers each whole local day.

The cache policy constants live here too so the scheduler, the sync path and
the read status all agree on one definition of "fresh" and "retained".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

# Sync window: a week of history (meeting density / availability) and three
# weeks forward (an offer may only name a time it knows is free). Bounded so a
# run stays at one paginated events.list per selected calendar.
DEFAULT_PAST_DAYS = 7
DEFAULT_FUTURE_DAYS = 21

# Old cached days are deleted after this many user-local days.
RETENTION_DAYS = 90

# A read is fresh while the last successful full-window sync is younger than
# this; the job runs every 6h, so this tolerates one missed day plus slack.
STALE_AFTER = timedelta(hours=26)


class BusyDayStatus(StrEnum):
    """How much the cache actually knows about one local day.

    Only ``ok`` means "this is the user's calendar right now". Everything else
    is copied from the connection state or the cache's own freshness, and a
    consumer must not read it as "free".
    """

    ok = "ok"
    stale = "stale"
    unknown = "unknown"
    disconnected = "disconnected"
    reauth_required = "reauth_required"
    revoked = "revoked"


class BusySyncStatus(StrEnum):
    """Outcome of one sync attempt (drives logging, never a user-facing value)."""

    synced = "synced"
    disconnected = "disconnected"
    inactive = "inactive"
    no_calendars = "no_calendars"
    failed = "failed"


@dataclass(frozen=True)
class BusyIntervalSpec:
    """A busy interval destined for storage: naive UTC, clipped to one day."""

    local_date: date
    starts_at: datetime
    ends_at: datetime
    all_day: bool
    source_calendar_id: str
    source_event_id: str


@dataclass(frozen=True)
class BusyInterval:
    """A busy interval as read back: tz-aware in the user's local zone."""

    starts_at: datetime
    ends_at: datetime
    all_day: bool
    source_calendar_id: str
    source_event_id: str


@dataclass(frozen=True)
class BusySyncResult:
    """What one ``sync_busy_for_user`` call did."""

    status: BusySyncStatus
    days_synced: int = 0
    intervals_synced: int = 0
    error: str | None = None


@dataclass(frozen=True)
class BusyDay:
    """The coach-facing read result for one local day.

    ``intervals`` is empty unless the day is cached; ``busy_seconds`` is the
    union of the day's intervals (overlapping meetings are not double-counted).
    ``is_fresh`` is the only thing a consumer should gate "the coach knows the
    calendar" on.
    """

    local_date: date
    status: BusyDayStatus
    intervals: tuple[BusyInterval, ...] = ()
    busy_seconds: int = 0
    synced_at: datetime | None = None
    last_error: str | None = None

    @property
    def is_fresh(self) -> bool:
        return self.status is BusyDayStatus.ok


# --- Local-day arithmetic ----------------------------------------------------


def to_naive_utc(dt: datetime) -> datetime:
    """Normalize a datetime to the naive-UTC shape the schema stores."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).replace(tzinfo=None)


def utc_naive_to_local(dt: datetime, tz: ZoneInfo) -> datetime:
    """Turn a stored naive-UTC instant back into a tz-aware local instant."""
    return dt.replace(tzinfo=UTC).astimezone(tz)


def local_day_window_utc(tz: ZoneInfo, d: date) -> tuple[datetime, datetime]:
    """Half-open ``[start, end)`` naive-UTC instants bracketing local day ``d``."""
    start = datetime.combine(d, time(0, 0, 0), tzinfo=tz)
    end = datetime.combine(d + timedelta(days=1), time(0, 0, 0), tzinfo=tz)
    return to_naive_utc(start), to_naive_utc(end)


def window_utc(tz: ZoneInfo, first_day: date, last_day: date) -> tuple[datetime, datetime]:
    """Half-open naive-UTC bounds covering local days ``first_day..last_day`` inclusive."""
    start, _ = local_day_window_utc(tz, first_day)
    _, end = local_day_window_utc(tz, last_day)
    return start, end


def union_seconds(intervals: Sequence[tuple[datetime, datetime]]) -> int:
    """Seconds covered by the union of ``intervals`` (overlaps counted once)."""
    ordered = sorted((start, end) for start, end in intervals if end > start)
    if not ordered:
        return 0
    covered = 0.0
    current_start, current_end = ordered[0]
    for start, end in ordered[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            covered += (current_end - current_start).total_seconds()
            current_start, current_end = start, end
    covered += (current_end - current_start).total_seconds()
    return int(round(covered))


# --- Event bucketing ---------------------------------------------------------


def bucket_events(
    events: Sequence[dict[str, Any]], tz: ZoneInfo, first_day: date, last_day: date
) -> dict[date, list[BusyIntervalSpec]]:
    """Group normalized events into per-local-day interval specs.

    ``first_day..last_day`` inclusive is the sync window; events are clipped to
    it. Days with no events are simply absent from the result — the sync path
    materializes an empty day row for each window day so "free" stays distinct
    from "never fetched".
    """
    buckets: dict[date, list[BusyIntervalSpec]] = {}
    for event in events:
        for spec in event_interval_specs(event, tz, first_day, last_day):
            buckets.setdefault(spec.local_date, []).append(spec)
    for day, specs in buckets.items():
        specs.sort(key=lambda spec: (spec.starts_at, spec.ends_at))
        # ``(user, local_date, calendar, event)`` is unique in storage; if Google
        # ever hands back the same instance twice in one response, keep one row
        # instead of turning the whole sync into an IntegrityError.
        seen: set[tuple[str, str]] = set()
        unique: list[BusyIntervalSpec] = []
        for spec in specs:
            identity = (spec.source_calendar_id, spec.source_event_id)
            if identity in seen:
                continue
            seen.add(identity)
            unique.append(spec)
        buckets[day] = unique
    return buckets


def event_interval_specs(
    event: dict[str, Any], tz: ZoneInfo, first_day: date, last_day: date
) -> list[BusyIntervalSpec]:
    """Clip one normalized event into per-local-day busy interval specs.

    Returns ``[]`` for zero-length/inverted events. The result never leaves
    ``[first_day, last_day]`` and never crosses a ``local_date`` boundary.
    """
    source_calendar_id = str(event["calendar_id"])
    source_event_id = str(event["id"])
    if event.get("all_day"):
        return _all_day_specs(event, tz, first_day, last_day, source_calendar_id, source_event_id)
    return _timed_specs(event, tz, first_day, last_day, source_calendar_id, source_event_id)


def _all_day_specs(
    event: dict[str, Any],
    tz: ZoneInfo,
    first_day: date,
    last_day: date,
    source_calendar_id: str,
    source_event_id: str,
) -> list[BusyIntervalSpec]:
    start_date: date = event["start_dt"]
    end_date_exclusive: date = event["end_dt"]
    specs: list[BusyIntervalSpec] = []
    d = max(start_date, first_day)
    # Google's all-day end date is exclusive, so the last busy day is end - 1.
    stop = min(end_date_exclusive - timedelta(days=1), last_day)
    while d <= stop:
        window_start, window_end = local_day_window_utc(tz, d)
        specs.append(
            BusyIntervalSpec(
                local_date=d,
                starts_at=window_start,
                ends_at=window_end,
                all_day=True,
                source_calendar_id=source_calendar_id,
                source_event_id=source_event_id,
            )
        )
        d += timedelta(days=1)
    return specs


def _timed_specs(
    event: dict[str, Any],
    tz: ZoneInfo,
    first_day: date,
    last_day: date,
    source_calendar_id: str,
    source_event_id: str,
) -> list[BusyIntervalSpec]:
    start = to_naive_utc(event["start_dt"])
    end = to_naive_utc(event["end_dt"])
    if end <= start:
        return []
    specs: list[BusyIntervalSpec] = []
    d = max(utc_naive_to_local(start, tz).date(), first_day)
    while d <= last_day:
        window_start, window_end = local_day_window_utc(tz, d)
        clipped_start = max(start, window_start)
        clipped_end = min(end, window_end)
        if clipped_start < clipped_end:
            specs.append(
                BusyIntervalSpec(
                    local_date=d,
                    starts_at=clipped_start,
                    ends_at=clipped_end,
                    all_day=False,
                    source_calendar_id=source_calendar_id,
                    source_event_id=source_event_id,
                )
            )
        if window_start >= end:
            break
        d += timedelta(days=1)
    return specs
