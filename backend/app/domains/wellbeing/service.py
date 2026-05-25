"""Wellbeing read-side service.

The single ``summary()`` function is the extraction-ready boundary every V2/V3
surface (dashboard tile, rail widget, journal enrichment, AI grounding) reads
through. Surfaces never join wellbeing tables directly.

Reads from ``wellbeing_daily_rollups`` for fast aggregates; falls back to raw
``wellbeing_events`` for ``by_hour`` (rollups don't carry hour granularity).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy import func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingDevice,
    WellbeingEvent,
    WellbeingLinkToken,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.rollups import (
    ACTIVITY_EVENTS,
    ANDROID_BLUR_EVENT,
    ANDROID_FOCUS_EVENT,
    MAX_SESSION_SECONDS,
    TERMINATOR_EVENTS,
    UNTERMINATED_GRACE_SECONDS,
    _compute_active_seconds,
    _ensure_utc,
)

logger = logging.getLogger(__name__)

TOP_DISTRACTIONS_LIMIT = 5
TOP_TITLES_PER_DOMAIN = 3


def _range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, time(0, 0, 0), tzinfo=UTC),
        datetime.combine(end, time(0, 0, 0), tzinfo=UTC) + timedelta(days=1),
    )


async def _by_hour_from_events(
    db: AsyncSession, user_id: str, start_dt: datetime, end_dt: datetime
) -> list[dict]:
    """Compute per-hour active_seconds by rerunning session pairing on raw events,
    bucketed by the hour the focus session started (UTC for V1).

    Handles both web (tab_focused/tab_blurred) and Android (app_focused/app_blurred)
    events, grouping by (device_id, domain_or_app_package).
    """
    result = await db.execute(
        select(WellbeingEvent)
        .where(
            WellbeingEvent.user_id == user_id,
            WellbeingEvent.occurred_at >= start_dt,
            WellbeingEvent.occurred_at < end_dt,
        )
        .order_by(WellbeingEvent.occurred_at.asc())
    )
    events = list(result.scalars().all())

    # Bucket by (device, domain_or_app_package) — separate web and android streams.
    sessions_by_hour: dict[int, int] = defaultdict(int)
    web_by_key: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    android_by_key: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for ev in events:
        if ev.app_package:
            android_by_key[(ev.device_id, ev.app_package.lower())].append(ev)
        elif ev.domain:
            web_by_key[(ev.device_id, ev.domain.lower())].append(ev)

    # --- Web session pairing (existing logic) ---
    for evs in web_by_key.values():
        evs.sort(key=lambda e: _ensure_utc(e.occurred_at))
        open_at: datetime | None = None
        last_activity: datetime | None = None
        for ev in evs:
            ts = _ensure_utc(ev.occurred_at)
            if ev.event_type == "tab_focused":
                if open_at is not None:
                    end_ts = (last_activity or open_at) + timedelta(
                        seconds=UNTERMINATED_GRACE_SECONDS
                    )
                    end_ts = min(end_ts, ts)
                    seconds = min(
                        MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds()))
                    )
                    sessions_by_hour[open_at.hour] += seconds
                open_at = ts
                last_activity = ts
            elif ev.event_type in TERMINATOR_EVENTS and open_at is not None:
                seconds = min(MAX_SESSION_SECONDS, max(0, int((ts - open_at).total_seconds())))
                sessions_by_hour[open_at.hour] += seconds
                open_at = None
                last_activity = None
            elif ev.event_type in ACTIVITY_EVENTS and open_at is not None:
                last_activity = ts
        if open_at is not None:
            end_ts = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
            end_ts = min(end_ts, end_dt)
            seconds = min(MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds())))
            sessions_by_hour[open_at.hour] += seconds

    # --- Android session pairing (app_focused → app_blurred) ---
    for evs in android_by_key.values():
        evs.sort(key=lambda e: _ensure_utc(e.occurred_at))
        open_at = None
        for ev in evs:
            ts = _ensure_utc(ev.occurred_at)
            if ev.event_type == ANDROID_FOCUS_EVENT:
                if open_at is not None:
                    end_ts = open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
                    end_ts = min(end_ts, ts)
                    seconds = min(
                        MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds()))
                    )
                    sessions_by_hour[open_at.hour] += seconds
                open_at = ts
            elif ev.event_type == ANDROID_BLUR_EVENT and open_at is not None:
                seconds = min(MAX_SESSION_SECONDS, max(0, int((ts - open_at).total_seconds())))
                sessions_by_hour[open_at.hour] += seconds
                open_at = None
        if open_at is not None:
            end_ts = open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
            end_ts = min(end_ts, end_dt)
            seconds = min(MAX_SESSION_SECONDS, max(0, int((end_ts - open_at).total_seconds())))
            sessions_by_hour[open_at.hour] += seconds

    return [{"hour": h, "active_seconds": sessions_by_hour.get(h, 0)} for h in range(24)]


async def _top_titles(
    db: AsyncSession, user_id: str, domain: str, start_dt: datetime, end_dt: datetime
) -> list[str]:
    result = await db.execute(
        select(WellbeingEvent.title, sa_func.count(WellbeingEvent.id).label("cnt"))
        .where(
            WellbeingEvent.user_id == user_id,
            WellbeingEvent.domain == domain,
            WellbeingEvent.occurred_at >= start_dt,
            WellbeingEvent.occurred_at < end_dt,
            WellbeingEvent.title.is_not(None),
        )
        .group_by(WellbeingEvent.title)
        .order_by(sa_func.count(WellbeingEvent.id).desc())
        .limit(TOP_TITLES_PER_DOMAIN)
    )
    return [row[0] for row in result.all() if row[0]]


async def _focus_block_compliance(
    db: AsyncSession,
    user_id: str,
    focus_blocks: list[tuple[datetime, datetime]],
) -> list[dict]:
    out: list[dict] = []
    for block_start, block_end in focus_blocks:
        bs = _ensure_utc(block_start)
        be = _ensure_utc(block_end)
        result = await db.execute(
            select(WellbeingEvent)
            .where(
                WellbeingEvent.user_id == user_id,
                WellbeingEvent.occurred_at >= bs,
                WellbeingEvent.occurred_at < be,
            )
            .order_by(WellbeingEvent.occurred_at.asc())
        )
        events = list(result.scalars().all())
        if not events:
            out.append(
                {
                    "block_start": bs,
                    "block_end": be,
                    "distraction_seconds": 0,
                    "opens_during_block": 0,
                    "top_domain": None,
                }
            )
            continue
        by_key: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
        for ev in events:
            by_key[(ev.device_id, ev.domain.lower())].append(ev)
        seconds_by_domain: dict[str, int] = defaultdict(int)
        for (_, dom), evs in by_key.items():
            evs.sort(key=lambda e: _ensure_utc(e.occurred_at))
            seconds_by_domain[dom] += _compute_active_seconds(evs, be)
        opens_during = sum(1 for e in events if e.event_type == "tab_focused")
        top_domain = (
            max(seconds_by_domain.items(), key=lambda kv: kv[1])[0] if seconds_by_domain else None
        )
        out.append(
            {
                "block_start": bs,
                "block_end": be,
                "distraction_seconds": int(sum(seconds_by_domain.values())),
                "opens_during_block": opens_during,
                "top_domain": top_domain,
            }
        )
    return out


async def summary(
    db: AsyncSession,
    user_id: str,
    start: date,
    end: date,
    *,
    group_by: str | None = None,  # accepted but informational; output always covers all groupings
    focus_blocks: list[tuple[datetime, datetime]] | None = None,
) -> dict:
    """The extraction-ready boundary. Returns the summary dict per the spec."""
    start_dt, end_dt = _range_bounds(start, end)

    rollups_result = await db.execute(
        select(WellbeingDailyRollup).where(
            WellbeingDailyRollup.user_id == user_id,
            WellbeingDailyRollup.date >= start,
            WellbeingDailyRollup.date <= end,
        )
    )
    rollups = list(rollups_result.scalars().all())

    by_domain: dict[tuple[str | None, str | None, str | None], dict] = {}
    by_category: dict[str, dict] = defaultdict(
        lambda: {"category": "other", "active_seconds": 0, "opens": 0}
    )

    for r in rollups:
        # Key: (platform, domain, app_package) — ensures web x.com and android
        # com.twitter.android are separate entries.
        key = (r.platform, r.domain, r.app_package)
        if key not in by_domain:
            by_domain[key] = {
                "domain": r.domain,
                "platform": r.platform,
                "app_package": r.app_package,
                "category": r.category,
                "active_seconds": 0,
                "opens": 0,
                "scroll_bursts": 0,
            }
        d = by_domain[key]
        d["category"] = r.category
        d["active_seconds"] += r.active_seconds
        d["opens"] += r.opens_count
        d["scroll_bursts"] += r.scroll_burst_count

        c = by_category[r.category]
        c["category"] = r.category
        c["active_seconds"] += r.active_seconds
        c["opens"] += r.opens_count

    by_domain_list = sorted(by_domain.values(), key=lambda x: x["active_seconds"], reverse=True)
    by_category_list = sorted(by_category.values(), key=lambda x: x["active_seconds"], reverse=True)

    totals = {
        "active_seconds": sum(d["active_seconds"] for d in by_domain_list),
        "opens": sum(d["opens"] for d in by_domain_list),
        "scroll_bursts": sum(d["scroll_bursts"] for d in by_domain_list),
    }

    by_hour = await _by_hour_from_events(db, user_id, start_dt, end_dt)

    top_distractions: list[dict] = []
    for d in by_domain_list[:TOP_DISTRACTIONS_LIMIT]:
        # Android entries have no page titles — skip _top_titles query.
        if d.get("platform") == "android" or not d.get("domain"):
            titles: list[str] = []
        else:
            titles = await _top_titles(db, user_id, d["domain"], start_dt, end_dt)
        top_distractions.append(
            {
                "domain": d["domain"],
                "platform": d.get("platform"),
                "app_package": d.get("app_package"),
                "active_seconds": d["active_seconds"],
                "top_titles": titles,
            }
        )

    focus_compliance: list[dict] = []
    if focus_blocks:
        focus_compliance = await _focus_block_compliance(db, user_id, focus_blocks)

    logger.debug(
        "Wellbeing summary user=%s start=%s end=%s domains=%d",
        user_id,
        start,
        end,
        len(by_domain_list),
    )

    return {
        "range": {"start": start, "end": end},
        "totals": totals,
        "by_domain": by_domain_list,
        "by_category": by_category_list,
        "by_hour": by_hour,
        "top_distractions": top_distractions,
        "focus_block_compliance": focus_compliance,
    }


async def wipe_user_data(db: AsyncSession, user_id: str) -> dict:
    """Delete every wellbeing row for ``user_id`` across all 5 tables.

    Order is dependency-safe: events and rollups have no FK dependents inside
    the wellbeing graph, so they go first; tracked_domains and link_tokens are
    user-scoped only; devices are deleted last so any FK from events to devices
    is already gone.

    Returns counts per table for the response body.
    """
    events_result = await db.execute(
        delete(WellbeingEvent).where(WellbeingEvent.user_id == user_id)
    )
    rollups_result = await db.execute(
        delete(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == user_id)
    )
    tracked_result = await db.execute(
        delete(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
    )
    link_tokens_result = await db.execute(
        delete(WellbeingLinkToken).where(WellbeingLinkToken.user_id == user_id)
    )
    devices_result = await db.execute(
        delete(WellbeingDevice).where(WellbeingDevice.user_id == user_id)
    )
    await db.flush()

    counts = {
        "events": int(events_result.rowcount or 0),
        "rollups": int(rollups_result.rowcount or 0),
        "tracked_domains": int(tracked_result.rowcount or 0),
        "link_tokens": int(link_tokens_result.rowcount or 0),
        "devices": int(devices_result.rowcount or 0),
    }
    logger.info("Wellbeing wipe user=%s counts=%s", user_id, counts)
    return counts
