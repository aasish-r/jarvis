"""Plan-vs-reality overlay for planner focus/task blocks.

Attention sessions come from wellbeing's public ``sessions`` seam: this module
groups a block's events by source, then calls ``group_sessions`` and
``session_seconds`` rather than re-implementing the open/close state machine or
importing rollup internals.

Labels stay raw here on purpose. Wellbeing's read models canonicalise display
labels (``com.google.android.youtube`` → ``YouTube``); the overlay reports what
the event actually named (``instagram.com``, ``com.instagram.android``) so the
UI's reality panel keeps its existing vocabulary.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingEvent
from app.domains.wellbeing.sessions import (
    ensure_utc,
    group_sessions,
    session_seconds,
    source_label,
)

BIG_OPEN_SECONDS = 5 * 60
REALITY_BLOCK_TYPES = {"focus", "task"}


def _event_key(event: WellbeingEvent) -> tuple[str, str]:
    return (event.device_id, source_label(event) or "")


def _build_block_reality(block: TimeBlock, events: list[WellbeingEvent]) -> dict:
    planned_seconds = max(
        0, int((ensure_utc(block.ends_at) - ensure_utc(block.starts_at)).total_seconds())
    )
    opens: list[dict] = []
    grouped_events: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for event in events:
        grouped_events[_event_key(event)].append(event)

    for grouped in grouped_events.values():
        grouped.sort(key=lambda event: ensure_utc(event.occurred_at))
        for session in group_sessions(grouped):
            first = session[0]
            duration_seconds = session_seconds(session, ensure_utc(block.ends_at))
            opens.append(
                {
                    "at": ensure_utc(first.occurred_at).isoformat(),
                    "label": source_label(first) or "unknown",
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

    window_start = min(ensure_utc(block.starts_at) for block in blocks)
    window_end = max(ensure_utc(block.ends_at) for block in blocks)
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
        block_start = ensure_utc(block.starts_at)
        block_end = ensure_utc(block.ends_at)
        block_events = [
            event for event in events if block_start <= ensure_utc(event.occurred_at) < block_end
        ]
        overlay[str(block.id)] = _build_block_reality(block, block_events)
    return overlay
