"""Plan-vs-reality overlay for planner focus blocks.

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

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cross_domain_reads import source_label as canonical_label
from app.core.time import day_bounds, user_tz
from app.domains.planner.models import DELETED_STATUS, SessionFeedback, TimeBlock
from app.domains.wellbeing.models import WellbeingEvent, WellbeingTrackedDomain
from app.domains.wellbeing.sessions import (
    ensure_utc,
    group_sessions,
    session_seconds,
    source_label,
)

BIG_OPEN_SECONDS = 5 * 60
REALITY_BLOCK_TYPES = {"focus"}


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


# --- Focus facts: one batched read for a run of days (#557) ----------------------
#
# The Focus page and the focus trend both need, for many days at once, which focus
# blocks counted, which tracked-app sessions opened inside them and which outside.
# ``load_focus_facts`` reads blocks, their check-ins and the wellbeing events for
# the whole run in three queries (never one set per day) and classifies every
# attention session against the focus windows. **Distraction** is a session's time
# inside a focus window; the rest is neutral outside-focus use.

#: A session never lasts past ``MAX_SESSION_SECONDS`` (30 min); how far back a
#: session that overlaps a window can start.
_SESSION_LOOKBACK = timedelta(minutes=30)


@dataclass
class AttentionSession:
    """One open-to-close use of a tracked app or site, classified against focus."""

    start: datetime
    end: datetime
    #: Canonical display label (YouTube web + app are one).
    label: str
    #: Seconds inside a counted focus window: distraction.
    in_focus_seconds: int = 0
    #: Seconds outside every focus window: neutral.
    outside_seconds: int = 0
    #: True when the open itself happened inside a focus window.
    opened_in_focus: bool = False
    #: An app or site the owner marked as work (category ``professional``): its
    #: time inside focus is neither distraction nor an in-focus open.
    work: bool = False

    @property
    def distracting_open(self) -> bool:
        """An open inside focus that counts as distraction (work never does)."""
        return self.opened_in_focus and not self.work


@dataclass
class FocusBlockFact:
    """One focus block with what happened inside it."""

    id: str
    title: str
    status: str
    start: datetime
    #: The planned end; a running session's end is ``now``.
    end: datetime
    #: A block counts toward focused minutes when it has begun and was not dropped.
    counts: bool
    focus_rating: int | None = None
    work_rating: int | None = None
    note: str | None = None
    #: Sessions overlapping the block, each with the seconds that fall inside it.
    slips: list[tuple[AttentionSession, int]] = field(default_factory=list)
    #: Sessions whose open fell inside the block, earliest first.
    opens: list[AttentionSession] = field(default_factory=list)

    @property
    def planned_minutes(self) -> int:
        return max(0, int((self.end - self.start).total_seconds() // 60))

    @property
    def distraction_seconds(self) -> int:
        return sum(seconds for _, seconds in self.slips)

    @property
    def focused_minutes(self) -> int:
        if not self.counts:
            return 0
        return max(0, self.planned_minutes - _round_minutes(self.distraction_seconds))


@dataclass
class FocusFacts:
    blocks: list[FocusBlockFact]
    sessions: list[AttentionSession]


def _round_minutes(seconds: int | float) -> int:
    return int(round(seconds / 60))


def _overlap_seconds(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> int:
    return max(0, int((min(a_end, b_end) - max(a_start, b_start)).total_seconds()))


def _merge_windows(windows: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _attention_sessions(
    events: list[WellbeingEvent], bound: datetime, work: set[tuple[str, str]]
) -> list[AttentionSession]:
    grouped: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for event in events:
        label = source_label(event)
        if label is not None:
            grouped[(event.device_id, label)].append(event)
    sessions: list[AttentionSession] = []
    for stream in grouped.values():
        stream.sort(key=lambda event: ensure_utc(event.occurred_at))
        for session in group_sessions(stream):
            first = session[0]
            start = ensure_utc(first.occurred_at)
            seconds = session_seconds(session, bound)
            sessions.append(
                AttentionSession(
                    start=start,
                    end=start + timedelta(seconds=seconds),
                    label=canonical_label(
                        {"domain": first.domain, "app_package": first.app_package}
                    ),
                    work=_tracking_key(first) in work,
                )
            )
    sessions.sort(key=lambda session: session.start)
    return sessions


async def load_focus_facts(
    db: AsyncSession,
    user_id: str,
    first_day: date,
    last_day: date,
    *,
    now: datetime | None = None,
) -> FocusFacts:
    """Focus blocks and classified attention sessions over local ``first_day``..``last_day``.

    Two queries however many days: the blocks with their check-ins, and the
    wellbeing events (padded by the longest session before the run).
    """
    now_utc = ensure_utc(now) if now is not None else datetime.now(UTC)
    tz = await user_tz(db, user_id)
    window_start = datetime.combine(first_day, time(0), tzinfo=tz).astimezone(UTC)
    window_end = datetime.combine(last_day + timedelta(days=1), time(0), tzinfo=tz).astimezone(UTC)
    rows = await db.execute(
        select(TimeBlock, SessionFeedback)
        .outerjoin(SessionFeedback, SessionFeedback.time_block_id == TimeBlock.id)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(REALITY_BLOCK_TYPES),
            # A deleted block never happened; a dropped one is listed, not counted.
            TimeBlock.status != DELETED_STATUS,
            TimeBlock.starts_at >= window_start,
            TimeBlock.starts_at < window_end,
        )
        .order_by(TimeBlock.starts_at.asc())
    )
    blocks: list[FocusBlockFact] = []
    for block, feedback in rows.all():
        start = ensure_utc(block.starts_at)
        end = ensure_utc(block.ends_at) if block.ends_at is not None else now_utc
        blocks.append(
            FocusBlockFact(
                id=str(block.id),
                title=block.title,
                status=block.status,
                start=start,
                end=max(start, end),
                counts=block.status != "cancelled" and start <= now_utc,
                focus_rating=feedback.focus_rating if feedback else None,
                work_rating=feedback.work_rating if feedback else None,
                note=(feedback.note or None) if feedback else None,
            )
        )

    event_rows = await db.execute(
        select(WellbeingEvent)
        .where(
            WellbeingEvent.user_id == user_id,
            WellbeingEvent.occurred_at >= window_start - _SESSION_LOOKBACK,
            WellbeingEvent.occurred_at < window_end,
        )
        .order_by(WellbeingEvent.occurred_at.asc())
    )
    work_rows = await db.execute(
        select(WellbeingTrackedDomain).where(
            WellbeingTrackedDomain.user_id == user_id,
            WellbeingTrackedDomain.category == "professional",
        )
    )
    work = {
        ("android", (item.app_package or "").lower())
        if item.kind == "android"
        else ("web", (item.domain or "").lower())
        for item in work_rows.scalars().all()
    }
    sessions = _attention_sessions(list(event_rows.scalars().all()), window_end, work)

    counted = [(block.start, block.end) for block in blocks if block.counts]
    merged = _merge_windows(counted)
    merged_starts = [start for start, _ in merged]
    merged_ends = [end for _, end in merged]
    for session in sessions:
        duration = int((session.end - session.start).total_seconds())
        inside = 0
        index = bisect_right(merged_ends, session.start)
        while index < len(merged) and merged[index][0] < max(session.end, session.start):
            inside += _overlap_seconds(session.start, session.end, *merged[index])
            index += 1
        inside = min(duration, inside)
        session.outside_seconds = duration - inside
        # Work during focus is focus: it adds no distraction seconds.
        session.in_focus_seconds = 0 if session.work else inside
        session.opened_in_focus = _starts_inside(merged, merged_starts, session.start)

    starts = [session.start for session in sessions]
    for block in blocks:
        if not block.counts:
            continue
        lo = bisect_left(starts, block.start - _SESSION_LOOKBACK)
        hi = bisect_left(starts, block.end)
        for session in sessions[lo:hi]:
            if session.work:
                continue
            share = _overlap_seconds(session.start, session.end, block.start, block.end)
            if share:
                block.slips.append((session, share))
            if block.start <= session.start < block.end:
                block.opens.append(session)
    return FocusFacts(blocks=blocks, sessions=sessions)


def _tracking_key(event: WellbeingEvent) -> tuple[str, str]:
    """How ingest matched the event to a tracked item: package on Android, domain on the web."""
    if event.app_package:
        return ("android", event.app_package.lower())
    return ("web", (event.domain or "").lower())


def _starts_inside(
    merged: list[tuple[datetime, datetime]], merged_starts: list[datetime], moment: datetime
) -> bool:
    index = bisect_right(merged_starts, moment) - 1
    return index >= 0 and moment < merged[index][1]
