from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingEvent
from app.domains.wellbeing.rollups import (
    ANDROID_BLUR_EVENT,
    ANDROID_FOCUS_EVENT,
    TERMINATOR_EVENTS,
    _compute_active_seconds,
    _compute_android_active_seconds,
    _ensure_utc,
)

BIG_OPEN_SECONDS = 5 * 60
REALITY_BLOCK_TYPES = {"focus", "task"}


def _label_for_event(event: WellbeingEvent) -> str:
    if event.domain:
        return event.domain.lower()
    if event.app_package:
        return event.app_package.lower()
    return "unknown"


def _event_key(event: WellbeingEvent) -> tuple[str, str]:
    return (event.device_id, (event.domain or event.app_package or "").lower())


def _is_open_event(event: WellbeingEvent) -> bool:
    return event.event_type in {"tab_focused", ANDROID_FOCUS_EVENT}


def _is_close_event(event: WellbeingEvent) -> bool:
    return event.event_type in TERMINATOR_EVENTS or event.event_type == ANDROID_BLUR_EVENT


def _session_duration_seconds(events: list[WellbeingEvent], block_end: datetime) -> int:
    if not events:
        return 0
    if events[0].event_type == ANDROID_FOCUS_EVENT:
        return _compute_android_active_seconds(events, _ensure_utc(block_end))
    return _compute_active_seconds(events, _ensure_utc(block_end))


def _sessions_for_events(events: list[WellbeingEvent]) -> list[list[WellbeingEvent]]:
    sessions: list[list[WellbeingEvent]] = []
    current: list[WellbeingEvent] = []
    for event in events:
        if _is_open_event(event):
            if current:
                sessions.append(current)
            current = [event]
            continue
        if current:
            current.append(event)
            if _is_close_event(event):
                sessions.append(current)
                current = []
    if current:
        sessions.append(current)
    return sessions


def _build_block_reality(block: TimeBlock, events: list[WellbeingEvent]) -> dict:
    planned_seconds = max(
        0, int((_ensure_utc(block.ends_at) - _ensure_utc(block.starts_at)).total_seconds())
    )
    opens: list[dict] = []
    grouped_events: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for event in events:
        grouped_events[_event_key(event)].append(event)

    for grouped in grouped_events.values():
        grouped.sort(key=lambda event: _ensure_utc(event.occurred_at))
        for session in _sessions_for_events(grouped):
            first = session[0]
            duration_seconds = _session_duration_seconds(session, block.ends_at)
            opens.append(
                {
                    "at": _ensure_utc(first.occurred_at).isoformat(),
                    "label": _label_for_event(first),
                    "duration_seconds": duration_seconds,
                    "big": duration_seconds >= BIG_OPEN_SECONDS,
                }
            )

    opens.sort(key=lambda record: record["at"])
    small_opens = [record for record in opens if not record["big"]]
    big_opens = [record for record in opens if record["big"]]
    total_lost_seconds = sum(record["duration_seconds"] for record in opens)

    return {
        "opens": opens,
        "small_count": len(small_opens),
        "small_seconds": sum(record["duration_seconds"] for record in small_opens),
        "big_count": len(big_opens),
        "big_seconds": sum(record["duration_seconds"] for record in big_opens),
        "total_lost_seconds": total_lost_seconds,
        "total_opens": len(opens),
        "focused_seconds": max(0, planned_seconds - total_lost_seconds),
        "planned_seconds": planned_seconds,
    }


async def get_reality_overlay(db: AsyncSession, user_id: str, day: date) -> dict[str, dict]:
    start_utc, end_utc = await day_bounds(db, user_id, day)
    block_result = await db.execute(
        select(TimeBlock)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "planned",
            TimeBlock.block_type.in_(REALITY_BLOCK_TYPES),
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
        )
        .order_by(TimeBlock.starts_at.asc())
    )
    blocks = list(block_result.scalars().all())
    if not blocks:
        return {}

    window_start = min(_ensure_utc(block.starts_at) for block in blocks)
    window_end = max(_ensure_utc(block.ends_at) for block in blocks)
    event_result = await db.execute(
        select(WellbeingEvent)
        .where(
            WellbeingEvent.user_id == user_id,
            WellbeingEvent.occurred_at >= window_start,
            WellbeingEvent.occurred_at < window_end,
        )
        .order_by(WellbeingEvent.occurred_at.asc())
    )
    events = list(event_result.scalars().all())

    overlay: dict[str, dict] = {}
    for block in blocks:
        block_start = _ensure_utc(block.starts_at)
        block_end = _ensure_utc(block.ends_at)
        block_events = [
            event for event in events if block_start <= _ensure_utc(event.occurred_at) < block_end
        ]
        overlay[str(block.id)] = _build_block_reality(block, block_events)
    return overlay
