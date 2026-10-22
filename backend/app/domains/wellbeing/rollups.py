"""Wellbeing daily rollups — aggregate raw events into per-day per-domain/app rows.

Recompute is idempotent: for each (user, date) we recompute every domain/app
that has any event on that date and UPSERT the resulting rollup rows. Rollups for
dates that no longer have any events are deleted so the table reflects truth.

Rollup key: ``(user_id, date, platform, COALESCE(domain, app_package))``.

**Web** ``active_seconds`` calculation: per (user, device, domain) timeline, pair
each ``tab_focused`` with the next ``tab_blurred``/``idle_30s``/``tab_closed``
event. If no terminator (e.g., Chrome MV3 SW was suspended before emitting
blur), the session closes at ``last_activity + UNTERMINATED_GRACE_SECONDS``
where ``last_activity`` is the latest scroll_burst within the session (or the
focus event itself if none). Each session is clamped to ``MAX_SESSION_SECONDS``
(1800s) — protects against forgotten-tab pathologies.

**Android** ``active_seconds`` calculation: pair ``app_focused`` → ``app_blurred``.
Android's UsageStatsManager produces guaranteed pairs, so unterminated-grace
logic is simpler — only needed at batch boundaries.

Cross-domain callers read this arithmetic through the public
``wellbeing.sessions`` seam (``group_sessions``/``session_seconds``), not through
the private wrappers here.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.domains.wellbeing.classifier import categorize, classify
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

# Android event types
ANDROID_FOCUS_EVENT = "app_focused"
ANDROID_BLUR_EVENT = "app_blurred"


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a stored instant to tz-aware UTC (naive is treated as UTC)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


# Internal call sites keep the historical private spelling; ``sessions``
# re-exports the public name for cross-domain consumers.
_ensure_utc = ensure_utc


async def _category_overrides(db: AsyncSession, user_id: str) -> dict[str, str]:
    """Return category overrides keyed by domain (for web) or app_package (for android).

    The dict key is always the lowercased identifier (domain or package name).
    """
    result = await db.execute(
        select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
    )
    overrides: dict[str, str] = {}
    for row in result.scalars().all():
        if row.kind == "android" and row.app_package:
            overrides[row.app_package.lower()] = row.category
        elif row.domain:
            overrides[row.domain.lower()] = row.category
    return overrides


class SessionWindow(NamedTuple):
    """A paired active session: focus at ``start``, close at ``end``.

    ``end`` already carries the ``UNTERMINATED_GRACE_SECONDS`` fallback and the
    ``MAX_SESSION_SECONDS`` clamp, so ``seconds`` is exactly the active seconds
    a rollup counts.
    """

    start: datetime
    end: datetime

    @property
    def seconds(self) -> int:
        return int((self.end - self.start).total_seconds())


def _clamp_session_end(start: datetime, end: datetime) -> datetime:
    """Cap a session at ``MAX_SESSION_SECONDS`` and never before it starts."""
    return max(start, min(end, start + timedelta(seconds=MAX_SESSION_SECONDS)))


def _iter_web_sessions(events: list[WellbeingEvent], day_end: datetime) -> Iterator[SessionWindow]:
    """Pair ``tab_focused`` with the next terminator, tracking scroll activity.

    ``events`` must be sorted by ``occurred_at`` ascending and scoped to a
    single (user, device, domain).

    For unterminated sessions (no blur/idle/close — typically because Chrome's
    MV3 service worker was suspended before emitting), the session closes at
    ``last_activity + UNTERMINATED_GRACE_SECONDS``, where ``last_activity`` is
    the latest ``scroll_burst`` in the session (or the focus event itself).
    """
    open_at: datetime | None = None
    last_activity: datetime | None = None
    for ev in events:
        ts = _ensure_utc(ev.occurred_at)
        if ev.event_type == "tab_focused":
            if open_at is not None:
                grace_end = (last_activity or open_at) + timedelta(
                    seconds=UNTERMINATED_GRACE_SECONDS
                )
                yield SessionWindow(open_at, _clamp_session_end(open_at, min(grace_end, ts)))
            open_at = ts
            last_activity = ts
        elif ev.event_type in TERMINATOR_EVENTS and open_at is not None:
            yield SessionWindow(open_at, _clamp_session_end(open_at, ts))
            open_at = None
            last_activity = None
        elif ev.event_type in ACTIVITY_EVENTS and open_at is not None:
            last_activity = ts
    if open_at is not None:
        grace_end = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
        yield SessionWindow(open_at, _clamp_session_end(open_at, min(grace_end, day_end)))


def _iter_android_sessions(
    events: list[WellbeingEvent], day_end: datetime
) -> Iterator[SessionWindow]:
    """Pair ``app_focused`` → ``app_blurred`` for Android usage sessions.

    Android's UsageStatsManager guarantees focus/blur pairs, so grace is only a
    batch-boundary fallback. ``events`` must be sorted by ``occurred_at``
    ascending and scoped to a single (user, device, app_package).
    """
    open_at: datetime | None = None
    for ev in events:
        ts = _ensure_utc(ev.occurred_at)
        if ev.event_type == ANDROID_FOCUS_EVENT:
            # A focus while already open shouldn't happen with Android's
            # guaranteed pairs, but guard against it with grace.
            if open_at is not None:
                grace_end = min(open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS), ts)
                yield SessionWindow(open_at, _clamp_session_end(open_at, grace_end))
            open_at = ts
        elif ev.event_type == ANDROID_BLUR_EVENT and open_at is not None:
            yield SessionWindow(open_at, _clamp_session_end(open_at, ts))
            open_at = None
    if open_at is not None:
        grace_end = min(open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS), day_end)
        yield SessionWindow(open_at, _clamp_session_end(open_at, grace_end))


def iter_paired_sessions(
    events: list[WellbeingEvent],
    day_end: datetime,
    *,
    platform: str | None = None,
) -> Iterator[SessionWindow]:
    """Yield the active session windows of one (user, device, source) stream.

    This is the single home of the session-pairing rule: which events open and
    close a session, the ``UNTERMINATED_GRACE_SECONDS`` fallback when no
    terminator arrives, and the ``MAX_SESSION_SECONDS`` clamp. Web and Android
    keep distinct semantics — web tracks the latest ``scroll_burst`` as
    ``last_activity``; Android pairs focus/blur.

    ``events`` must be sorted by ``occurred_at`` ascending and scoped to a
    single source. ``platform`` is inferred from ``app_package`` when omitted.
    """
    if platform is None:
        platform = "android" if events and events[0].app_package else "web"
    if platform == "android":
        yield from _iter_android_sessions(events, day_end)
    else:
        yield from _iter_web_sessions(events, day_end)


def _sum_session_seconds(windows: Iterable[SessionWindow]) -> int:
    return sum(window.seconds for window in windows)


def _compute_active_seconds(events: list[WellbeingEvent], day_end: datetime) -> int:
    """Active seconds for a web (user, device, domain) stream."""
    return _sum_session_seconds(iter_paired_sessions(events, day_end, platform="web"))


def _compute_android_active_seconds(events: list[WellbeingEvent], day_end: datetime) -> int:
    """Active seconds for an Android (user, device, app_package) stream."""
    return _sum_session_seconds(iter_paired_sessions(events, day_end, platform="android"))


async def recompute_rollups_for_dates(
    db: AsyncSession, user_id: str, dates: Iterable[date]
) -> None:
    """Recompute rollups for ``user_id`` over the given local dates (user's tz).

    Called synchronously after each ingest batch. Idempotent: deletes the
    existing rollup rows for those dates and rebuilds from raw events.

    ``dates`` are interpreted as LOCAL dates in the user's tz (per D-10/D-12);
    each local day is mapped to its UTC window through the ``app.core.time``
    clock contract before querying raw events.
    """
    dates = list(dates)
    if not dates:
        return

    overrides = await _category_overrides(db, user_id)

    # Wipe existing rollups for these dates (clean upsert).
    await db.execute(
        delete(WellbeingDailyRollup).where(
            WellbeingDailyRollup.user_id == user_id,
            WellbeingDailyRollup.date.in_(dates),
        )
    )

    for d in dates:
        day_start, day_end = await day_bounds(db, user_id, d)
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

        # Separate web vs android events, bucket by key (domain or app_package)
        web_by_domain: dict[str, list[WellbeingEvent]] = defaultdict(list)
        android_by_pkg: dict[str, list[WellbeingEvent]] = defaultdict(list)
        for ev in events:
            if ev.app_package:
                android_by_pkg[ev.app_package.lower()].append(ev)
            elif ev.domain:
                web_by_domain[ev.domain.lower()].append(ev)

        # --- Web rollups (existing behavior) ---
        for domain, domain_events in web_by_domain.items():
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
                    platform="web",
                    category=category,
                    opens_count=opens_count,
                    active_seconds=active_seconds,
                    scroll_burst_count=scroll_burst_count,
                    first_seen_at=first_seen,
                    last_seen_at=last_seen,
                    computed_at=datetime.now(UTC),
                )
            )

        # --- Android rollups ---
        for pkg, pkg_events in android_by_pkg.items():
            # Per-device active-seconds
            by_device: dict[str, list[WellbeingEvent]] = defaultdict(list)
            for ev in pkg_events:
                by_device[ev.device_id].append(ev)
            active_seconds = 0
            for dev_events in by_device.values():
                dev_events.sort(key=lambda e: _ensure_utc(e.occurred_at))
                active_seconds += _compute_android_active_seconds(dev_events, day_end)

            opens_count = sum(1 for e in pkg_events if e.event_type == ANDROID_FOCUS_EVENT)
            first_seen = min(_ensure_utc(e.occurred_at) for e in pkg_events)
            last_seen = max(_ensure_utc(e.occurred_at) for e in pkg_events)
            category = overrides.get(pkg, classify(app_package=pkg))

            db.add(
                WellbeingDailyRollup(
                    user_id=user_id,
                    date=d,
                    domain=None,
                    platform="android",
                    app_package=pkg,
                    category=category,
                    opens_count=opens_count,
                    active_seconds=active_seconds,
                    scroll_burst_count=0,
                    first_seen_at=first_seen,
                    last_seen_at=last_seen,
                    computed_at=datetime.now(UTC),
                )
            )

    await db.flush()
    logger.info("Wellbeing rollups recomputed user=%s dates=%d", user_id, len(dates))
