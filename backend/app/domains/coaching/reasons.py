"""The coaching reason vocabulary — the single source of reasons.

The eight reasons are the closed set from design record §5.11: a reason is not a
label, it selects the intervention. Since ADR-0035 the reason lives on the item
itself — a cancelled block's ``cancellation_reason``, a skipped task's event
reason — so there is no stored vocabulary to translate at the read boundary.

The missed-reason mix is a ``SignalRead`` for the #173 framework (the name is
wire-stable). Since ADR-0035 it reads the reasons on dropped items — cancelled
blocks and skipped tasks — rather than session-feedback missed reasons. It states
the dominant reason with its occurrence count and never uses a calendar window
(Ruling 3): the honesty lives in the number, not the elapsed time.
"""

from __future__ import annotations

import enum
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read
from app.domains.tasks.events_models import TaskEvent


class Reason(enum.StrEnum):
    """The closed eight-reason taxonomy (design record §5.11)."""

    no_cue = "no-cue"
    capacity = "capacity"
    too_hard = "too-hard"
    unclear = "unclear"
    avoidance = "avoidance"
    no_longer_matters = "no-longer-matters"
    context_changed = "context-changed"
    replaced = "replaced"


# Declaration order is the deterministic tie-break for equal-count reasons.
REASONS: tuple[str, ...] = tuple(reason.value for reason in Reason)

# Occurrence-count sample for the mix; no calendar window (Ruling 3).
MISSED_REASON_SAMPLE_SIZE = 8
# Mirrors the repo's ≥5-per-category detector idiom.
MISSED_REASON_MINIMUM = 5
# Mirrors the old 0.6 done-rate floor: a mix only speaks for a clear majority.
MISSED_REASON_DOMINANCE = 0.6

_REASON_ORDER: Mapping[Reason, int] = {reason: index for index, reason in enumerate(Reason)}


# The user-facing meaning of each reason (§5.11 "What it actually means").
REASON_MEANINGS: Mapping[Reason, str] = {
    Reason.no_cue: "you forgot — the cue was missing",
    Reason.capacity: "the week was too heavy",
    Reason.too_hard: "the step was too hard",
    Reason.unclear: "you didn't know where to start",
    Reason.avoidance: "you didn't want to face it",
    Reason.no_longer_matters: "it stopped mattering",
    Reason.context_changed: "your context changed",
    Reason.replaced: "something else took its place",
}

# The reason selects the intervention (§5.11 "What the coach does"), asked as one
# question because the coach's opener is one question per turn (§12 I10).
REASON_QUESTIONS: Mapping[Reason, str] = {
    Reason.no_cue: "Want to add or move the cue so it actually comes up?",
    Reason.capacity: "Want to shrink next week or take a capacity week?",
    Reason.too_hard: "Want to make the step permanently smaller?",
    Reason.unclear: "Want to spell out the first two minutes?",
    Reason.avoidance: "What makes it feel heavy?",
    Reason.no_longer_matters: "Want to drop it and name what takes its place?",
    Reason.context_changed: "Want to rebuild the cue for how your days look now?",
    Reason.replaced: "Want to record what replaced it?",
}


def _dominant_reason(
    reasons: list[Reason],
) -> tuple[Reason, int] | None:
    """The most common reason, ties broken by declaration order, or ``None``."""
    if not reasons:
        return None
    counts = Counter(reasons)
    return max(counts.items(), key=lambda item: (item[1], -_REASON_ORDER[item[0]]))


def _as_utc(value: datetime) -> datetime:
    """Treat a naive stored timestamp as UTC, as the rest of the schema does."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _recent_drop_reasons(db: AsyncSession, user_id: str) -> list[str]:
    """The reasons on the most recent dropped items, newest event first.

    A dropped block carries its reason on ``cancellation_reason``; a skipped task
    carries it on the task event log. Both are the item's own write (ADR-0035), so
    the mix reads the same facts the day view shows.
    """
    block_rows = (
        await db.execute(
            select(TimeBlock.starts_at, TimeBlock.cancellation_reason)
            .where(
                TimeBlock.user_id == user_id,
                TimeBlock.status == "cancelled",
                TimeBlock.cancellation_reason.is_not(None),
            )
            .order_by(TimeBlock.starts_at.desc(), TimeBlock.id.desc())
            .limit(MISSED_REASON_SAMPLE_SIZE)
        )
    ).all()
    event_rows = (
        await db.execute(
            select(TaskEvent.created_at, TaskEvent.reason)
            .where(
                TaskEvent.user_id == user_id,
                TaskEvent.to_status == "skipped",
                TaskEvent.reason.is_not(None),
            )
            .order_by(TaskEvent.created_at.desc(), TaskEvent.id.desc())
            .limit(MISSED_REASON_SAMPLE_SIZE)
        )
    ).all()
    rows = [(stamp, reason) for stamp, reason in block_rows + event_rows if stamp is not None]
    rows.sort(key=lambda row: _as_utc(row[0]), reverse=True)
    return [reason for _, reason in rows[:MISSED_REASON_SAMPLE_SIZE]]


async def read_missed_reason_mix(ctx: CoachContext) -> list[Signal]:
    """The dominant reason across the last dropped items, with its count.

    Consent: the reasons on cancelled blocks and skipped tasks describe planner
    structure and the day plan, so they sit under the ``calendar_timetable``
    family; switching that off stops this read without deleting anything.
    """
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return []

    sample = await _recent_drop_reasons(ctx.db, ctx.user_id)
    mapped = [reason for value in sample if (reason := _parse_reason(value)) is not None]
    if len(mapped) < MISSED_REASON_MINIMUM:
        return []

    dominant = _dominant_reason(mapped)
    if dominant is None:
        return []
    reason, count = dominant
    if count / len(mapped) < MISSED_REASON_DOMINANCE:
        return []

    return [
        Signal(
            kind="missed_reason_mix",
            priority=PRIORITY_PATTERN,
            severity="info",
            sample_size=len(sample),
            minimum=MISSED_REASON_MINIMUM,
            statement=(
                f"{count} of your last {len(sample)} dropped items say {REASON_MEANINGS[reason]}."
            ),
            question=REASON_QUESTIONS[reason],
            cooldown=COOLDOWN_PATTERN,
        )
    ]


def _parse_reason(value: str) -> Reason | None:
    try:
        return Reason(value)
    except ValueError:
        return None


__all__ = [
    "MISSED_REASON_DOMINANCE",
    "MISSED_REASON_MINIMUM",
    "MISSED_REASON_SAMPLE_SIZE",
    "REASONS",
    "REASON_MEANINGS",
    "REASON_QUESTIONS",
    "Reason",
    "read_missed_reason_mix",
]
