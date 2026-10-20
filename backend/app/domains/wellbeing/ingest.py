"""Batch ingest of engagement events from Chrome extension and Android Automate.

Validates each event against the user's allowlist (only enabled entries
in ``wellbeing_tracked_domains``), drops titles for domains with
``capture_titles=False``, persists events, and triggers rollup recompute
for the union of dates touched by the batch.

Web events use ``domain`` as the tracking key; Android events use ``app_package``.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import to_local, user_tz
from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingEvent,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.schemas import IngestEvent

logger = logging.getLogger(__name__)

VALID_EVENT_TYPES = {
    "tab_opened",
    "tab_focused",
    "tab_blurred",
    "tab_closed",
    "scroll_burst",
    "idle_30s",
    "app_focused",
    "app_blurred",
}


def _normalize_domain(raw: str) -> str:
    d = (raw or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    return d


def _occurred_at_to_utc(occurred_at: datetime) -> datetime:
    if occurred_at.tzinfo is None:
        return occurred_at.replace(tzinfo=UTC)
    return occurred_at.astimezone(UTC)


async def _load_existing_android_keys(
    db: AsyncSession,
    device_id: str,
    events: list[IngestEvent],
) -> set[tuple[str, str, datetime]]:
    """Pre-load existing android event keys for dedup.

    Returns a set of (event_type, app_package, occurred_at) tuples
    for the given device within the date range of the batch.
    """
    if not events:
        return set()

    # Determine the date range covered by the batch
    timestamps = [_occurred_at_to_utc(ev.occurred_at) for ev in events]
    min_ts = min(timestamps)
    max_ts = max(timestamps)

    result = await db.execute(
        select(
            WellbeingEvent.event_type,
            WellbeingEvent.app_package,
            WellbeingEvent.occurred_at,
        ).where(
            and_(
                WellbeingEvent.device_id == device_id,
                WellbeingEvent.platform == "android",
                WellbeingEvent.occurred_at >= min_ts,
                WellbeingEvent.occurred_at <= max_ts,
            )
        )
    )

    return {(row.event_type, row.app_package, row.occurred_at) for row in result.all()}


async def ingest_events(
    db: AsyncSession,
    device: WellbeingDevice,
    events: list[IngestEvent],
    *,
    platform: str | None = None,
) -> tuple[dict[str, int], set[date]]:
    """Persist ``events`` for ``device``'s user.

    Returns ``(counts, dates_touched)`` where:
      * ``counts`` is ``{"accepted": N, "skipped": M}``
      * ``dates_touched`` is the set of **user-local** dates covered by accepted
        events — caller passes this to ``rollups.recompute_rollups_for_dates``,
        whose contract is local dates. Stored ``occurred_at`` is UTC, so each
        instant converts through ``to_local`` before its date is read.
    """
    user_id = device.user_id
    is_android = platform == "android"
    effective_platform = platform or "web"
    tz = await user_tz(db, user_id)

    # Load the appropriate allowlist
    tracked_result = await db.execute(
        select(WellbeingTrackedDomain).where(
            and_(
                WellbeingTrackedDomain.user_id == user_id,
                WellbeingTrackedDomain.kind == ("android" if is_android else "web"),
            )
        )
    )
    tracked_rows = tracked_result.scalars().all()

    if is_android:
        tracked: dict[str, WellbeingTrackedDomain] = {
            (t.app_package or "").lower(): t for t in tracked_rows
        }
    else:
        tracked = {(t.domain or "").lower(): t for t in tracked_rows}

    # For android: pre-load existing event keys for dedup
    existing_android_keys: set[tuple[str, str, datetime]] = set()
    if is_android:
        existing_android_keys = await _load_existing_android_keys(db, device.id, events)

    accepted = 0
    skipped = 0
    dates_touched: set[date] = set()

    for ev in events:
        if ev.event_type not in VALID_EVENT_TYPES:
            skipped += 1
            continue

        if is_android:
            # Android path: use app_package as tracking key
            app_package = (ev.app_package or "").strip().lower()
            if not app_package:
                skipped += 1
                continue
            td = tracked.get(app_package)
            if td is None or not td.enabled:
                skipped += 1
                continue

            occurred_at = _occurred_at_to_utc(ev.occurred_at)

            # Dedup: skip if same (device_id, event_type, app_package, occurred_at)
            dedup_key = (ev.event_type, app_package, occurred_at)
            if dedup_key in existing_android_keys:
                skipped += 1
                continue
            # Track newly inserted keys to dedup within the same batch
            existing_android_keys.add(dedup_key)

            db.add(
                WellbeingEvent(
                    user_id=user_id,
                    device_id=device.id,
                    event_type=ev.event_type,
                    domain=None,
                    platform=effective_platform,
                    app_package=app_package,
                    title=None,
                    occurred_at=occurred_at,
                    data=ev.data,
                )
            )
            dates_touched.add(to_local(occurred_at, tz).date())
            accepted += 1
        else:
            # Web path: use domain as tracking key (original behavior)
            domain = _normalize_domain(ev.domain)
            if not domain:
                skipped += 1
                continue
            td = tracked.get(domain)
            if td is None or not td.enabled:
                skipped += 1
                continue

            title = ev.title if td.capture_titles else None
            occurred_at = _occurred_at_to_utc(ev.occurred_at)

            db.add(
                WellbeingEvent(
                    user_id=user_id,
                    device_id=device.id,
                    event_type=ev.event_type,
                    domain=domain,
                    platform=effective_platform,
                    app_package=None,
                    title=title,
                    occurred_at=occurred_at,
                    data=ev.data,
                )
            )
            dates_touched.add(to_local(occurred_at, tz).date())
            accepted += 1

    device.last_seen_at = datetime.now(UTC)
    await db.flush()
    if accepted:
        write_effect(EffectResource.wellbeing)

    logger.info(
        "Wellbeing ingest user=%s device=%s platform=%s accepted=%d skipped=%d dates=%d",
        user_id,
        device.id,
        effective_platform,
        accepted,
        skipped,
        len(dates_touched),
    )
    return {"accepted": accepted, "skipped": skipped}, dates_touched
