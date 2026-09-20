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
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy import func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cross_domain_reads import source_label as canonical_source_label
from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds
from app.domains.wellbeing.classifier import categorize, classify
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
    _compute_android_active_seconds,
    _ensure_utc,
)
from app.domains.wellbeing.schemas import TrackedDomainUpsert

logger = logging.getLogger(__name__)

TOP_DISTRACTIONS_LIMIT = 5
TOP_TITLES_PER_DOMAIN = 3


def _source_label_for_event(event: WellbeingEvent) -> str | None:
    if event.domain:
        return event.domain.lower()
    if event.app_package:
        return event.app_package.lower()
    return None


def _group_session_events(
    events: list[WellbeingEvent],
) -> dict[tuple[str, str], list[WellbeingEvent]]:
    grouped: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for event in events:
        label = _source_label_for_event(event)
        if label is None:
            continue
        grouped[(event.device_id, label)].append(event)
    for grouped_events in grouped.values():
        grouped_events.sort(key=lambda event: _ensure_utc(event.occurred_at))
    return grouped


def _sessions_for_events(events: list[WellbeingEvent]) -> list[list[WellbeingEvent]]:
    sessions: list[list[WellbeingEvent]] = []
    current: list[WellbeingEvent] = []
    for event in events:
        if event.event_type in {"tab_focused", ANDROID_FOCUS_EVENT}:
            if current:
                sessions.append(current)
            current = [event]
            continue
        if current:
            current.append(event)
            if event.event_type in TERMINATOR_EVENTS or event.event_type == ANDROID_BLUR_EVENT:
                sessions.append(current)
                current = []
    if current:
        sessions.append(current)
    return sessions


def _canonical_source_label_for_event(event: WellbeingEvent) -> str:
    return canonical_source_label({"domain": event.domain, "app_package": event.app_package})


def _closed_focus_blocks(
    focus_blocks: list[tuple[datetime, datetime | None]] | None,
) -> list[tuple[datetime, datetime]]:
    """Drop blocks without an end (in-progress sessions) so overlap/compliance math is defined."""
    return [(start, end) for start, end in (focus_blocks or []) if end is not None]


def _segment_overlaps_focus(
    start_dt: datetime, end_dt: datetime, focus_blocks: list[tuple[datetime, datetime]]
) -> bool:
    return any(
        start_dt < _ensure_utc(block_end) and end_dt > _ensure_utc(block_start)
        for block_start, block_end in focus_blocks
    )


def _segment_window(events: list[WellbeingEvent], day_end: datetime) -> tuple[datetime, datetime]:
    start_dt = _ensure_utc(events[0].occurred_at)
    if events[0].app_package:
        open_at: datetime | None = None
        end_dt = start_dt
        for event in events:
            ts = _ensure_utc(event.occurred_at)
            if event.event_type == ANDROID_FOCUS_EVENT:
                if open_at is not None:
                    end_ts = min(open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS), ts)
                    end_dt = max(end_dt, end_ts)
                open_at = ts
            elif event.event_type == ANDROID_BLUR_EVENT and open_at is not None:
                end_dt = ts
                open_at = None
        if open_at is not None:
            end_dt = min(open_at + timedelta(seconds=UNTERMINATED_GRACE_SECONDS), day_end)
            return start_dt, max(start_dt, end_dt)
        return start_dt, max(start_dt, end_dt)

    open_at = None
    last_activity: datetime | None = None
    end_dt = start_dt
    for event in events:
        ts = _ensure_utc(event.occurred_at)
        if event.event_type == "tab_focused":
            if open_at is not None:
                end_ts = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
                end_ts = min(end_ts, ts)
                end_dt = max(end_dt, end_ts)
            open_at = ts
            last_activity = ts
        elif event.event_type in TERMINATOR_EVENTS and open_at is not None:
            end_dt = max(end_dt, ts)
            open_at = None
            last_activity = None
        elif event.event_type in ACTIVITY_EVENTS and open_at is not None:
            last_activity = ts
    if open_at is not None:
        end_ts = (last_activity or open_at) + timedelta(seconds=UNTERMINATED_GRACE_SECONDS)
        end_ts = min(end_ts, day_end)
        end_dt = max(end_dt, end_ts)
    return start_dt, end_dt


def _events_to_segment(
    events: list[WellbeingEvent],
    *,
    day_end: datetime,
    category: str,
    focus_blocks: list[tuple[datetime, datetime]],
    active_seconds: int,
) -> dict | None:
    if not events:
        return None

    start_dt, end_dt = _segment_window(events, day_end)
    opens = sum(1 for event in events if event.event_type in {"tab_focused", ANDROID_FOCUS_EVENT})
    if opens == 0:
        return None

    return {
        "start": start_dt,
        "end": end_dt,
        "label": _canonical_source_label_for_event(events[0]),
        "opens": opens,
        "active_minutes": round(active_seconds / 60),
        "category": category,
        "overlaps_planned_focus": _segment_overlaps_focus(start_dt, end_dt, focus_blocks),
    }


async def planner_day_wellbeing(
    db: AsyncSession,
    user_id: str,
    day: date,
    *,
    focus_blocks: list[tuple[datetime, datetime | None]] | None = None,
) -> dict:
    start_dt, end_dt = await day_bounds(db, user_id, day)
    focus_blocks = _closed_focus_blocks(focus_blocks)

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

    segments: list[dict] = []
    top_distractions_by_source: dict[tuple[str, str], dict] = {}
    total_active_seconds = 0
    total_opens = 0
    for (_, source_label), events_for_source in _group_session_events(events).items():
        first_event = events_for_source[0]
        platform = "android" if first_event.app_package else "web"
        category = (
            classify(app_package=source_label)
            if platform == "android"
            else categorize(source_label)
        )
        source_active_seconds = 0
        source_opens = 0
        for session in _sessions_for_events(events_for_source):
            if platform == "android":
                active_seconds = _compute_android_active_seconds(session, end_dt)
            else:
                active_seconds = _compute_active_seconds(session, end_dt)
            source_active_seconds += active_seconds
            source_opens += sum(
                1 for event in session if event.event_type in {"tab_focused", ANDROID_FOCUS_EVENT}
            )
            segment = _events_to_segment(
                session,
                day_end=end_dt,
                category=category,
                focus_blocks=focus_blocks,
                active_seconds=active_seconds,
            )
            if segment is not None:
                segments.append(segment)
        total_active_seconds += source_active_seconds
        total_opens += source_opens
        distraction_key = (platform, source_label)
        if distraction_key not in top_distractions_by_source:
            top_distractions_by_source[distraction_key] = {
                "domain": source_label if platform == "web" else None,
                "platform": platform,
                "app_package": source_label if platform == "android" else None,
                "active_seconds": 0,
                "top_titles": []
                if platform == "android"
                else await _top_titles(db, user_id, source_label, start_dt, end_dt),
            }
        top_distractions_by_source[distraction_key]["active_seconds"] += active_seconds

    segments.sort(key=lambda segment: (segment["start"], segment["label"]))
    top_distractions = sorted(
        top_distractions_by_source.values(),
        key=lambda item: item["active_seconds"],
        reverse=True,
    )
    focus_block_compliance = await _focus_block_compliance(db, user_id, focus_blocks)

    return {
        "totals": {
            "lost_minutes": round(total_active_seconds / 60),
            "opens": total_opens,
        },
        "segments": segments,
        "top_distractions": top_distractions[:TOP_DISTRACTIONS_LIMIT],
        "focus_block_compliance": focus_block_compliance,
    }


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
            label = _source_label_for_event(ev)
            if label is None:
                continue
            by_key[(ev.device_id, label)].append(ev)
        seconds_by_domain: dict[str, int] = defaultdict(int)
        for (_, dom), evs in by_key.items():
            evs.sort(key=lambda e: _ensure_utc(e.occurred_at))
            if evs[0].app_package:
                seconds_by_domain[dom] += _compute_android_active_seconds(evs, be)
            else:
                seconds_by_domain[dom] += _compute_active_seconds(evs, be)
        opens_during = sum(
            1 for e in events if e.event_type in {"tab_focused", ANDROID_FOCUS_EVENT}
        )
        top_domain = None
        if seconds_by_domain:
            top_label = max(seconds_by_domain.items(), key=lambda kv: kv[1])[0]
            top_event = next(
                (ev for ev in events if _source_label_for_event(ev) == top_label),
                None,
            )
            top_domain = (
                _canonical_source_label_for_event(top_event) if top_event is not None else top_label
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
    focus_blocks: list[tuple[datetime, datetime | None]] | None = None,
) -> dict:
    """The extraction-ready boundary. Returns the summary dict per the spec."""
    start_dt, _ = await day_bounds(db, user_id, start)
    _, end_dt = await day_bounds(db, user_id, end)
    focus_blocks = _closed_focus_blocks(focus_blocks)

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
    write_effect(EffectResource.wellbeing)

    counts = {
        "events": int(events_result.rowcount or 0),
        "rollups": int(rollups_result.rowcount or 0),
        "tracked_domains": int(tracked_result.rowcount or 0),
        "link_tokens": int(link_tokens_result.rowcount or 0),
        "devices": int(devices_result.rowcount or 0),
    }
    logger.info("Wellbeing wipe user=%s counts=%s", user_id, counts)
    return counts


# --- Paired devices (JWT) ---


async def list_devices(db: AsyncSession, user_id: str) -> list[WellbeingDevice]:
    """The user's paired devices, newest first."""
    result = await db.execute(
        select(WellbeingDevice)
        .where(WellbeingDevice.user_id == user_id)
        .order_by(WellbeingDevice.created_at.desc())
    )
    return list(result.scalars().all())


async def revoke_device(db: AsyncSession, user_id: str, device_id: str) -> bool:
    """Stamp ``revoked_at`` on an owned device. False when not found."""
    result = await db.execute(
        select(WellbeingDevice).where(
            WellbeingDevice.id == device_id, WellbeingDevice.user_id == user_id
        )
    )
    device = result.scalar_one_or_none()
    if device is None:
        return False
    if device.revoked_at is None:
        device.revoked_at = datetime.now(UTC)
        await db.flush()
    write_effect(EffectResource.wellbeing)
    return True


# --- Tracked domains (JWT + device plane) ---


async def list_tracked_domains(
    db: AsyncSession, user_id: str, kind: str | None = None
) -> list[WellbeingTrackedDomain]:
    stmt = select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
    if kind is not None:
        stmt = stmt.where(WellbeingTrackedDomain.kind == kind)
    stmt = stmt.order_by(WellbeingTrackedDomain.domain.asc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def upsert_tracked_domain(
    db: AsyncSession, user_id: str, payload: TrackedDomainUpsert
) -> WellbeingTrackedDomain:
    """Upsert a web domain or Android package. Raises ValueError when it names neither."""
    if payload.app_package is not None:
        app_pkg = payload.app_package.strip().lower()
        if not app_pkg:
            raise ValueError("app_package required")
        result = await db.execute(
            select(WellbeingTrackedDomain).where(
                WellbeingTrackedDomain.user_id == user_id,
                WellbeingTrackedDomain.kind == "android",
                WellbeingTrackedDomain.app_package == app_pkg,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = WellbeingTrackedDomain(
                user_id=user_id,
                kind="android",
                app_package=app_pkg,
                category=payload.category or classify(app_package=app_pkg),
                enabled=payload.enabled if payload.enabled is not None else True,
                capture_titles=(
                    payload.capture_titles if payload.capture_titles is not None else False
                ),
            )
            db.add(row)
        else:
            if payload.category is not None:
                row.category = payload.category
            if payload.enabled is not None:
                row.enabled = payload.enabled
            if payload.capture_titles is not None:
                row.capture_titles = payload.capture_titles
    else:
        domain = (payload.domain or "").strip().lower()
        if not domain:
            raise ValueError("domain required")
        result = await db.execute(
            select(WellbeingTrackedDomain).where(
                WellbeingTrackedDomain.user_id == user_id,
                WellbeingTrackedDomain.kind == "web",
                WellbeingTrackedDomain.domain == domain,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = WellbeingTrackedDomain(
                user_id=user_id,
                kind="web",
                domain=domain,
                category=payload.category or categorize(domain),
                enabled=payload.enabled if payload.enabled is not None else True,
                capture_titles=(
                    payload.capture_titles if payload.capture_titles is not None else True
                ),
            )
            db.add(row)
        else:
            if payload.category is not None:
                row.category = payload.category
            if payload.enabled is not None:
                row.enabled = payload.enabled
            if payload.capture_titles is not None:
                row.capture_titles = payload.capture_titles
    await db.flush()
    await db.refresh(row)
    write_effect(EffectResource.wellbeing)
    return row


async def delete_tracked_domain(db: AsyncSession, user_id: str, identifier: str) -> bool:
    """Delete the tracked web domain or Android package named by ``identifier``."""
    normalized = identifier.strip().lower()
    result = await db.execute(
        select(WellbeingTrackedDomain).where(
            WellbeingTrackedDomain.user_id == user_id,
            or_(
                WellbeingTrackedDomain.domain == normalized,
                WellbeingTrackedDomain.app_package == normalized,
            ),
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return False
    await db.delete(row)
    await db.flush()
    write_effect(EffectResource.wellbeing)
    return True


async def tracked_web_domains(db: AsyncSession, user_id: str) -> list[str]:
    """Enabled web domains for the device config plane, in allowlist order."""
    result = await db.execute(
        select(WellbeingTrackedDomain).where(
            WellbeingTrackedDomain.user_id == user_id,
            WellbeingTrackedDomain.enabled.is_(True),
            WellbeingTrackedDomain.kind == "web",
        )
    )
    return [row.domain for row in result.scalars().all() if row.domain]
