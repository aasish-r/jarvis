"""The coaching reason vocabulary — the single source of reasons.

The eight reasons are the closed set from design record §5.11: a reason is not a
label, it selects the intervention. The planner already ships a five-value
vocabulary for missed focus sessions (``SessionMissedReason``); it is translated
here, at the read boundary, so historical rows can be read without migrating
stored values.

``chose_something_else`` maps to ``no-longer-matters``: legacy rows never
captured a replacement, so the honest reading is "stopped mattering"; a named
replacement is the disposition path that resolves ``replaced`` (#178 decision).

The missed-reason mix is a ``SignalRead`` for the #173 framework. It states the
dominant reason with its occurrence count and never uses a calendar window
(Ruling 3): the honesty lives in the number, not the elapsed time.
"""

from __future__ import annotations

import enum
from collections import Counter
from collections.abc import Mapping

from sqlalchemy import select

from app.domains.coaching.context import CoachContext
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read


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

# The five values ``SessionFeedbackForm`` already collects
# (``SessionMissedReason``), translated at the boundary. Stored rows are never
# rewritten.
LEGACY_MISSED_REASON_MAP: Mapping[str, Reason] = {
    "tired": Reason.capacity,
    "interrupted": Reason.context_changed,
    "avoiding": Reason.avoidance,
    "unclear_what_to_do": Reason.unclear,
    # Decided on issue #178: legacy rows never captured a replacement, so the
    # honest value is "stopped mattering"; a named replacement is the
    # disposition path that resolves ``replaced``.
    "chose_something_else": Reason.no_longer_matters,
}

# Occurrence-count sample for the mix; no calendar window (Ruling 3).
MISSED_REASON_SAMPLE_SIZE = 8
# Mirrors the repo's ≥5-per-category detector idiom.
MISSED_REASON_MINIMUM = 5
# Mirrors the old 0.6 done-rate floor: a mix only speaks for a clear majority.
MISSED_REASON_DOMINANCE = 0.6

_REASON_ORDER: Mapping[Reason, int] = {reason: index for index, reason in enumerate(Reason)}


def reason_from_legacy(value: str | None) -> Reason | None:
    """Translate one legacy session-missed reason; unknown values map to ``None``."""
    if not value:
        return None
    return LEGACY_MISSED_REASON_MAP.get(value)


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


async def read_missed_reason_mix(ctx: CoachContext) -> list[Signal]:
    """The dominant reason across the last classified misses, with its count.

    Consent: session feedback describes planner structure and the day plan, so
    it sits under the ``calendar_timetable`` family; switching that off stops
    this read without deleting anything.
    """
    if not await may_read(ctx.db, ctx.user_id, ConsentFamily.CALENDAR_TIMETABLE):
        return []

    result = await ctx.db.execute(
        select(SessionFeedback.missed_reason)
        .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
        .where(
            SessionFeedback.user_id == ctx.user_id,
            TimeBlock.status == "missed",
            SessionFeedback.missed_reason.is_not(None),
        )
        .order_by(TimeBlock.starts_at.desc(), TimeBlock.id.desc())
        .limit(MISSED_REASON_SAMPLE_SIZE)
    )
    sample = [row[0] for row in result.all()]
    mapped = [reason for value in sample if (reason := reason_from_legacy(value)) is not None]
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
            statement=(f"{count} of your last {len(sample)} misses say {REASON_MEANINGS[reason]}."),
            question=REASON_QUESTIONS[reason],
            cooldown=COOLDOWN_PATTERN,
        )
    ]


__all__ = [
    "LEGACY_MISSED_REASON_MAP",
    "MISSED_REASON_DOMINANCE",
    "MISSED_REASON_MINIMUM",
    "MISSED_REASON_SAMPLE_SIZE",
    "REASONS",
    "REASON_MEANINGS",
    "REASON_QUESTIONS",
    "Reason",
    "read_missed_reason_mix",
    "reason_from_legacy",
]
