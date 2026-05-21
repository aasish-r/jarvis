"""Batch ingest of engagement events from the Chrome extension.

Validates each event against the user's allowlist (only enabled domains
in ``wellbeing_tracked_domains``), drops titles for domains with
``capture_titles=False``, persists events, and triggers rollup recompute
for the union of dates touched by the batch.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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


async def ingest_events(
    db: AsyncSession,
    device: WellbeingDevice,
    events: list[IngestEvent],
) -> tuple[dict[str, int], set[date]]:
    """Persist ``events`` for ``device``'s user.

    Returns ``(counts, dates_touched)`` where:
      * ``counts`` is ``{"accepted": N, "skipped": M}``
      * ``dates_touched`` is the set of UTC dates covered by accepted events
        — caller passes this to ``rollups.recompute_rollups_for_dates``.
    """
    user_id = device.user_id

    tracked_result = await db.execute(
        select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
    )
    tracked = {t.domain.lower(): t for t in tracked_result.scalars().all()}

    accepted = 0
    skipped = 0
    dates_touched: set[date] = set()

    for ev in events:
        if ev.event_type not in VALID_EVENT_TYPES:
            skipped += 1
            continue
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
                title=title,
                occurred_at=occurred_at,
                data=ev.data,
            )
        )
        dates_touched.add(occurred_at.date())
        accepted += 1

    device.last_seen_at = datetime.now(UTC)
    await db.flush()

    logger.info(
        "Wellbeing ingest user=%s device=%s accepted=%d skipped=%d dates=%d",
        user_id,
        device.id,
        accepted,
        skipped,
        len(dates_touched),
    )
    return {"accepted": accepted, "skipped": skipped}, dates_touched
