"""Wellbeing daily rollups — aggregate raw events into per-day per-domain rows.

Recompute is idempotent: for each (user, date) we recompute every domain that
has any event on that date and UPSERT the resulting rollup rows. Rollups for
dates that no longer have any events are deleted so the table reflects truth.

``active_seconds`` calculation: per (user, device, domain) timeline, pair each
``tab_focused`` with the next ``tab_blurred``/``idle_30s``/``tab_closed`` event.
If no terminator (e.g., Chrome MV3 SW was suspended before emitting blur), the
session closes at ``last_activity + UNTERMINATED_GRACE_SECONDS`` where
``last_activity`` is the latest scroll_burst within the session (or the focus
event itself if none). Each session is clamped to ``MAX_SESSION_SECONDS``
(1800s) — protects against forgotten-tab pathologies.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import User
from app.domains.wellbeing.classifier import categorize
from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingEvent,
    WellbeingTrackedDomain,
)

logger = logging.getLogger(__name__)

MAX_SESSION_SECONDS = 1800
TERMINATOR_EVENTS = {"tab_blurred", "idle_30s", "tab_closed"}
ACTIVITY_EVENTS = {"tab_focused", "scroll_burst"}
# When a focus session has no terminator (MV3 service worker can drop the
# blur/idle/close on shutdown), close it at last_activity + this grace.
# Matches chrome.idle.setDetectionInterval(30) — beyond this, Chrome itself
# would have fired idle_30s.
UNTERMINATED_GRACE_SECONDS = 30


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _day_bounds(user_tz: ZoneInfo, d: date) -> tuple[datetime, datetime]:
    """Return the (start_utc, end_utc) UTC instants spanning the user's local day ``d``.

    Per D-10: rollups bucket events under the user's local day, not UTC. For
    ``Asia/Kolkata`` (UTC+5:30), ``d=2026-01-16`` yields UTC ``2026-01-15T18:30:00``
    .. ``2026-01-16T18:30:00`` — events at UTC 18:30 land in the IST Jan 16 row.
    """
    local_start = datetime.combine(d, time(0, 0, 0), tzinfo=user_tz)
    local_end = local_start + timedelta(days=1)
    return local_start.astimezone(UTC), local_end.astimezone(UTC)


async def _category_overrides(db: AsyncSession, user_id: str) -> dict[str, str]:
    result = await db.execute(
        select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
    )
    return {row.domain.lower(): row.category for row in result.scalars().all()}


def _compute_active_seconds(events: list[WellbeingEvent], day_end: datetime) -> int:
    """Pair tab_focused with subsequent terminator; clamp each session.

    ``events`` must be sorted by ``occurred_at`` ascending and scoped to a
    single (user, device, domain) — the caller groups them.

    For unterminated sessions (no blur/idle/close — typically because Chrome's
    MV3 service worker was suspended before emitting), we close at
    ``last_activity + UNTERMINATED_GRACE_SECONDS`` instead of end-of-day.
    """
    total = 0
    open_at: datetime | None = None
    last_activity: datetime | None = None
    for ev in events:
        ts = _ensure_utc(ev.occurred_at)
        if ev.event_type == "tab_focused":
            if open_at is not None:
                end_ts = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
                end_ts = min(end_ts, ts)
                seconds = min(MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds())))
                total += seconds
            open_at = ts
            last_activity = ts
        elif ev.event_type in TERMINATOR_EVENTS and open_at is not None:
            seconds = min(MAX_SESSION_SECONDS, max(0, int((ts - open_at).total_seconds())))
            total += seconds
            open_at = None
            last_activity = None
        elif ev.event_type in ACTIVITY_EVENTS and open_at is not None:
            last_activity = ts
    if open_at is not None:
        end_ts = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
        end_ts = min(end_ts, day_end)
        seconds = min(MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds())))
        total += seconds
    return total


async def recompute_rollups_for_dates(
    db: AsyncSession, user_id: str, dates: Iterable[date]
) -> None:
    """Recompute rollups for ``user_id`` over the given local dates (user's tz).

    Called synchronously after each ingest batch. Idempotent: deletes the
    existing rollup rows for those dates and rebuilds from raw events.

    ``dates`` are interpreted as LOCAL dates in the user's tz (per D-10/D-12);
    the per-day window is mapped to UTC via :func:`_day_bounds` before querying
    raw events.
    """
    dates = list(dates)
    if not dates:
        return

    # Per D-10: fetch the user's tz ONCE at function entry — the user is constant
    # across the date loop, and we want to read users.timezone exactly once per
    # recompute call (no per-date round-trips).
    tz_result = await db.execute(select(User.timezone).where(User.id == user_id))
    user_tz = ZoneInfo(tz_result.scalar_one())

    overrides = await _category_overrides(db, user_id)

    # Wipe existing rollups for these dates (clean upsert).
    await db.execute(
        delete(WellbeingDailyRollup).where(
            WellbeingDailyRollup.user_id == user_id,
            WellbeingDailyRollup.date.in_(dates),
        )
    )

    for d in dates:
        day_start, day_end = _day_bounds(user_tz, d)
        result = await db.execute(
            select(WellbeingEvent)
            .where(
                WellbeingEvent.user_id == user_id,
                WellbeingEvent.occurred_at >= day_start,
                WellbeingEvent.occurred_at < day_end,
            )
            .order_by(WellbeingEvent.occurred_at.asc())
        )
        events = list(result.scalars().all())
        if not events:
            continue

        # Bucket by domain
        by_domain: dict[str, list[WellbeingEvent]] = defaultdict(list)
        for ev in events:
            by_domain[ev.domain.lower()].append(ev)

        for domain, domain_events in by_domain.items():
            # Per-device active-seconds (so device A and device B can overlap honestly).
            by_device: dict[str, list[WellbeingEvent]] = defaultdict(list)
            for ev in domain_events:
                by_device[ev.device_id].append(ev)
            active_seconds = 0
            for dev_events in by_device.values():
                dev_events.sort(key=lambda e: _ensure_utc(e.occurred_at))
                active_seconds += _compute_active_seconds(dev_events, day_end)

            opens_count = sum(1 for e in domain_events if e.event_type == "tab_focused")
            scroll_burst_count = sum(1 for e in domain_events if e.event_type == "scroll_burst")
            first_seen = min(_ensure_utc(e.occurred_at) for e in domain_events)
            last_seen = max(_ensure_utc(e.occurred_at) for e in domain_events)
            category = overrides.get(domain, categorize(domain))

            db.add(
                WellbeingDailyRollup(
                    user_id=user_id,
                    date=d,
                    domain=domain,
                    category=category,
                    opens_count=opens_count,
                    active_seconds=active_seconds,
                    scroll_burst_count=scroll_burst_count,
                    first_seen_at=first_seen,
                    last_seen_at=last_seen,
                    computed_at=datetime.now(UTC),
                )
            )

    await db.flush()
    logger.info("Wellbeing rollups recomputed user=%s dates=%d", user_id, len(dates))
