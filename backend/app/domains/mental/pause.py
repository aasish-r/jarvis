"""The focus pause on the server (#557): context, recording and themes.

- ``pause_context``: is a focus block running for the device's owner (its planned
  window or an in-progress focus session), today's remaining windows, this week's
  change text (read from coaching's contract row with a plain DB read, never by
  importing coaching), up to 3 shortcut theme labels, and the tracked items with
  whether each pauses (``pause_enabled`` and not category ``professional``).
- ``record_pause``: write one ``FocusPause`` for every outcome; for an answer,
  compose the reply and pick the theme. A failed or slow model leaves no reply but
  the record is still written, and the device still opens the app for
  ``OPEN_MINUTES``.
- ``theme_summary``: themes with counts and an example quote, and pause counts,
  for the Focus page's "why" card (``pause_themes``).

Windows. A planned focus block pauses between its ``starts_at`` and ``ends_at``
while it is still ``planned``; a block ticked done or dropped stops pausing. A
focus session (``in_progress``) pauses until it is finished; it ends at its
planned end while that is ahead (a session started with a length), else the
context gives it a rolling end ``SESSION_HORIZON_MINUTES`` ahead, and never a
``minutes_left``, and devices refresh the context on their own
cadence. Nothing outside these windows ever pauses.
"""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Date, DateTime, String, Text, column, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.focus_pause import (
    PauseReplyInput,
    PauseTask,
    clean_label,
    compose_pause_reply,
    normalise_label,
)
from app.ai.llm import get_llm_client
from app.config import settings
from app.core.cross_domain_reads import source_label
from app.core.time import day_bounds, user_tz, week_span
from app.domains.mental.models import FocusPause
from app.domains.mental.pause_themes import (
    MIN_ANSWERS,
    read_day_pauses,
    read_theme_summary,
    recent_theme_labels,
)
from app.domains.mental.schemas import (
    FocusWhy,
    PauseAction,
    PauseContextResponse,
    PauseReply,
    PauseRequest,
    PauseResponse,
    PauseTrackedItem,
    PauseWindow,
)
from app.domains.planner.models import DELETED_STATUS, TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingTrackedDomain

logger = logging.getLogger(__name__)

#: How long the app or site opens after a pause without pausing again (AC10).
OPEN_MINUTES = 5
#: How far ahead an open-ended focus session's window reaches in the context.
SESSION_HORIZON_MINUTES = 60
#: Shortcuts are the most-used theme labels of this many recent days.
SHORTCUT_DAYS = 14
SHORTCUT_COUNT = 3
#: Labels the reply may join: the most-used of this many recent days.
THEME_LOOKBACK_DAYS = 90
THEME_LABELS_FOR_REPLY = 30
#: The reply waits this long for the model, then gives up (no reply line).
REPLY_TIMEOUT_SECONDS = 8.0
#: Task statuses that are finished work, never offered for a split.
_CLOSED_TASK_STATUSES = frozenset({"done", "skipped"})

# Coaching owns the behaviour contract; mental reads this week's change from its
# row with a plain table read and never imports coaching (mental README).
_BEHAVIOUR_CONTRACTS = table(
    "coach_behaviour_contracts",
    column("user_id", String),
    column("week_start", Date),
    column("behaviour", Text),
    column("updated_at", DateTime),
    column("created_at", DateTime),
)


def _utc(instant: datetime) -> datetime:
    """An aware UTC instant (SQLite hands stored instants back naive, already UTC)."""
    if instant.tzinfo is None:
        return instant.replace(tzinfo=UTC)
    return instant.astimezone(UTC)


def _naive_utc(instant: datetime) -> datetime:
    return _utc(instant).replace(tzinfo=None)


@dataclass(frozen=True)
class _Window:
    block: TimeBlock
    starts_at: datetime
    ends_at: datetime
    source: str

    def covers(self, instant: datetime) -> bool:
        return self.starts_at <= instant < self.ends_at

    def as_schema(self) -> PauseWindow:
        return PauseWindow(
            time_block_id=self.block.id,
            title=self.block.title,
            starts_at=self.starts_at,
            ends_at=self.ends_at,
            source=self.source,  # type: ignore[arg-type]
        )


async def _focus_windows(db: AsyncSession, user_id: str, now: datetime) -> list[_Window]:
    """Today's focus windows that have not ended by ``now``, in start order.

    The running focus session first (it is the owner's explicit start), then the
    planned focus blocks of the local day that are still ``planned``.
    """
    tz = await user_tz(db, user_id)
    _day_start, day_end = await day_bounds(db, user_id, now.astimezone(tz).date())
    session = (
        await db.execute(
            select(TimeBlock).where(
                TimeBlock.user_id == user_id,
                TimeBlock.status == "in_progress",
                TimeBlock.block_type == "focus",
            )
        )
    ).scalar_one_or_none()
    windows: list[_Window] = []
    if session is not None:
        starts = _utc(session.starts_at)
        horizon = now + timedelta(minutes=SESSION_HORIZON_MINUTES)
        # A session runs until Finish: its planned end while that is ahead,
        # then the rolling horizon (#577; one running session everywhere).
        planned_end = _utc(session.ends_at) if session.ends_at is not None else None
        ends = planned_end if planned_end is not None and planned_end > now else horizon
        windows.append(_Window(session, starts, ends, "session"))
    planned = (
        (
            await db.execute(
                select(TimeBlock)
                .where(
                    TimeBlock.user_id == user_id,
                    TimeBlock.status == "planned",
                    TimeBlock.block_type == "focus",
                    TimeBlock.ends_at.is_not(None),
                    TimeBlock.starts_at < day_end,
                    TimeBlock.ends_at > now,
                )
                .order_by(TimeBlock.starts_at, TimeBlock.id)
            )
        )
        .scalars()
        .all()
    )
    for block in planned:
        starts, ends = _utc(block.starts_at), _utc(block.ends_at)
        if ends > now and starts < ends:
            windows.append(_Window(block, starts, ends, "planned"))
    windows.sort(key=lambda window: (window.source != "session", window.starts_at))
    return windows


def _running(windows: list[_Window], instant: datetime) -> _Window | None:
    """The window running at ``instant``: a session wins, else the latest-started block."""
    covering = [window for window in windows if window.covers(instant)]
    if not covering:
        return None
    sessions = [window for window in covering if window.source == "session"]
    if sessions:
        return sessions[0]
    return max(covering, key=lambda window: window.starts_at)


async def _this_weeks_change(db: AsyncSession, user_id: str, now: datetime) -> str | None:
    """The behaviour set in last week's Weekly review, which is this week's change.

    A contract's ``week_start`` is the reviewed week; its behaviour runs the week
    after, so this week's change is the contract of the week before this one.
    """
    tz = await user_tz(db, user_id)
    monday, _ = week_span(now.astimezone(tz).date())
    reviewed: date = monday - timedelta(days=7)
    row = (
        await db.execute(
            select(_BEHAVIOUR_CONTRACTS.c.behaviour)
            .where(
                _BEHAVIOUR_CONTRACTS.c.user_id == user_id,
                _BEHAVIOUR_CONTRACTS.c.week_start == reviewed,
            )
            .order_by(
                _BEHAVIOUR_CONTRACTS.c.updated_at.desc(),
                _BEHAVIOUR_CONTRACTS.c.created_at.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    text = " ".join((row or "").split())
    return text or None


def _pauses(item: WellbeingTrackedDomain) -> bool:
    """An item pauses only when its pause is on and it is not marked work (AC19)."""
    return bool(item.enabled and item.pause_enabled and item.category != "professional")


async def _tracked_items(db: AsyncSession, user_id: str) -> list[PauseTrackedItem]:
    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain)
                .where(
                    WellbeingTrackedDomain.user_id == user_id,
                    WellbeingTrackedDomain.enabled.is_(True),
                )
                .order_by(
                    WellbeingTrackedDomain.kind,
                    WellbeingTrackedDomain.domain,
                    WellbeingTrackedDomain.app_package,
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        PauseTrackedItem(
            id=row.id,
            kind="android" if row.kind == "android" else "web",
            domain=row.domain,
            app_package=row.app_package,
            label=source_label({"domain": row.domain, "app_package": row.app_package}),
            pauses=_pauses(row),
        )
        for row in rows
    ]


async def build_pause_context(
    db: AsyncSession, user_id: str, now: datetime
) -> PauseContextResponse:
    """The pause context for ``user_id`` at ``now`` (the route's clock-free core)."""
    now = _utc(now)
    windows = await _focus_windows(db, user_id, now)
    running = _running(windows, now)
    minutes_left: int | None = None
    if running is not None and running.source == "planned":
        minutes_left = max(1, math.ceil((running.ends_at - now).total_seconds() / 60))
    shortcuts = await recent_theme_labels(
        db, user_id, now - timedelta(days=SHORTCUT_DAYS), SHORTCUT_COUNT
    )
    return PauseContextResponse(
        now=now,
        running=running.as_schema() if running is not None else None,
        minutes_left=minutes_left,
        windows=[window.as_schema() for window in windows],
        change=await _this_weeks_change(db, user_id, now),
        shortcuts=shortcuts,
        tracked=await _tracked_items(db, user_id),
        open_minutes=OPEN_MINUTES,
    )


async def pause_context(db: AsyncSession, device: WellbeingDevice) -> PauseContextResponse:
    """What the device needs to decide, offline, whether to pause."""
    return await build_pause_context(db, device.user_id, datetime.now(UTC))


# --- recording a pause -------------------------------------------------------------


async def _owned_block(db: AsyncSession, user_id: str, block_id: str | None) -> TimeBlock | None:
    """The device's block when it still exists and is the owner's focus block."""
    if not block_id:
        return None
    block = await db.get(TimeBlock, block_id)
    if (
        block is None
        or block.user_id != user_id
        or block.block_type != "focus"
        or block.status == DELETED_STATUS
    ):
        return None
    return block


async def _resolve_block(
    db: AsyncSession, user_id: str, request: PauseRequest, occurred: datetime
) -> TimeBlock | None:
    """The block the pause interrupted: the server's running window, else the device's.

    The device decides offline, so its block may have just been finished or
    deleted; a block that no longer exists is never invented (unattributed).
    """
    running = _running(await _focus_windows(db, user_id, occurred), occurred)
    if running is not None:
        return running.block
    return await _owned_block(db, user_id, request.time_block_id)


def _open_tasks(block: TimeBlock | None) -> tuple[PauseTask, ...]:
    if block is None:
        return ()
    return tuple(
        PauseTask(id=task.id, title=task.title)
        for task in block.tasks
        if task.deleted_at is None and task.status not in _CLOSED_TASK_STATUSES
    )


def _match_label(label: str, labels: list[str]) -> str:
    """An existing label that ``label`` means exactly (case and spacing aside), or it."""
    key = normalise_label(label)
    for existing in labels:
        if normalise_label(existing) == key:
            return existing
    return clean_label(label)


async def _latest_reason(db: AsyncSession, user_id: str, theme: str) -> str | None:
    return (
        await db.execute(
            select(FocusPause.reason)
            .where(
                FocusPause.user_id == user_id,
                FocusPause.theme == theme,
                FocusPause.reason.is_not(None),
            )
            .order_by(FocusPause.occurred_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _compose(
    payload: PauseReplyInput,
) -> tuple[PauseReply | None, str | None, str | None]:
    """The reply, theme and reason from one model call; ``(None, None, None)`` on failure."""
    try:
        draft = await asyncio.wait_for(
            compose_pause_reply(get_llm_client(settings.simple_model), payload),
            timeout=REPLY_TIMEOUT_SECONDS,
        )
    except Exception:
        logger.warning("Focus pause reply failed; recording without a reply", exc_info=True)
        return None, None, None
    action = None
    if draft.split_task_id is not None:
        task = next(task for task in payload.tasks if task.id == draft.split_task_id)
        action = PauseAction(kind="split_task", task_id=task.id, task_title=task.title)
    reply = PauseReply(headline=draft.headline, body=draft.body, action=action)
    return reply, draft.theme, draft.reason


async def record_pause(
    db: AsyncSession, device: WellbeingDevice, request: PauseRequest
) -> PauseResponse:
    """Record the owner's choice at a pause and return the reply and theme."""
    user_id = device.user_id
    now = datetime.now(UTC)
    occurred = _utc(request.occurred_at) if request.occurred_at is not None else now
    if occurred > now:
        occurred = now
    block = await _resolve_block(db, user_id, request, occurred)

    answer: str | None = None
    theme: str | None = None
    reason: str | None = None
    reply: PauseReply | None = None
    if request.outcome == "answered":
        labels = await recent_theme_labels(
            db, user_id, now - timedelta(days=THEME_LOOKBACK_DAYS), THEME_LABELS_FOR_REPLY
        )
        shortcut = (request.shortcut or "").strip()
        typed = " ".join((request.answer or "").split())
        if shortcut and not typed:
            # A shortcut tap joins that theme with no model call.
            theme = _match_label(shortcut, labels)
            answer = theme
            reason = await _latest_reason(db, user_id, theme)
        else:
            answer = typed
            reply, theme, reason = await _compose(
                PauseReplyInput(
                    answer=typed,
                    block_title=block.title if block is not None else None,
                    tasks=_open_tasks(block),
                    themes=tuple(labels),
                    opened=source_label(
                        {"domain": request.domain, "app_package": request.app_package}
                    ),
                )
            )
            if theme is None:
                # No model: join a label the answer states exactly, or keep a short
                # answer as its own label (the consolidation job tidies it later).
                matched = _match_label(typed, labels)
                if matched in labels or len(typed) <= 40:
                    theme = matched or None

    pause = FocusPause(
        user_id=user_id,
        device_id=device.id,
        occurred_at=_naive_utc(occurred),
        platform=request.platform,
        app_package=request.app_package.strip().lower() if request.app_package else None,
        domain=request.domain.strip().lower() if request.domain else None,
        time_block_id=block.id if block is not None else None,
        outcome=request.outcome,
        answer=answer,
        theme=theme,
        reason=reason,
        reply_headline=reply.headline if reply is not None else None,
        reply_body=reply.body if reply is not None else None,
    )
    db.add(pause)
    await db.flush()
    logger.info(
        "Focus pause recorded user=%s outcome=%s block=%s replied=%s",
        user_id,
        request.outcome,
        pause.time_block_id,
        reply is not None,
    )
    return PauseResponse(
        id=pause.id,
        outcome=request.outcome,
        reply=reply,
        theme=theme,
        open_minutes=OPEN_MINUTES,
    )


async def theme_summary(db: AsyncSession, user_id: str, start: date, end: date) -> FocusWhy:
    """The "why" themes and pause counts for the local days ``start``..``end``."""
    return await read_theme_summary(db, user_id, start, end)


async def day_pauses(db: AsyncSession, user_id: str, day: date):
    """The pauses shown on one local day, with how they ended (the Day view)."""
    return await read_day_pauses(db, user_id, day)


__all__ = [
    "day_pauses",
    "MIN_ANSWERS",
    "OPEN_MINUTES",
    "build_pause_context",
    "pause_context",
    "record_pause",
    "theme_summary",
]
