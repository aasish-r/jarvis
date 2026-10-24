"""Health and period context, offered as one question (#187).

Ruling 17: the coach **may** read health and sleep, and it may **not** act on
sensitive context without asking. This detector produces at most one
pattern-priority ``Signal`` whose only job is to notice a coincidence between
the user's recorded health context and a cluster of dropped items, and to ask
about it.
It never states an inference chain, never names the data source, never proposes
a plan change, and never writes anything: the signal framework is the delivery
path (service -> reads -> here), and the question is worded by the coach from
``statement`` + ``question``.

Two observations, one signal (deterministic precedence, period first because it
is the more specific context):

1. **Period overlap.** At least two of the last five drops landed on a day with
   a recorded menstrual period. The period days come from the health domain's
   own read (``health.periods.period_overlap`` over the drop dates), never from
   a derived cycle phase — the coach may say "on a day your period was
   recorded", not "in your luteal phase".
2. **Short sleep.** At least two of the last five drops landed the morning
   after a night of under six hours, using the sleep domain's inferred picture
   and only ``signal_eligible`` nights (#194 already excluded phone-only and
   low-confidence inference).

Drops are cancelled blocks, the item's own outcome (ADR-0035); there is no
stored ``missed`` status to read.

Consent (Ruling 17, #171): health context is read only when **both**
``activity_health`` and ``cycle`` are on; both default off. Planner drops are
ordinary plan structure, so that read also needs ``calendar_timetable`` (the
same family the missed-reason mix uses). The gates run before any health or
planner query, so a switched-off family costs one settings read and nothing
else. Switching a family off deletes nothing and is reversible.
"""

from __future__ import annotations

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local, user_tz
from app.core.time import today as user_today
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.health.periods import period_overlap
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read
from app.domains.sleep.service import read_sleep_inference

#: Wire-stable signal kind; also the state-row key (ref-less, one condition).
HEALTH_CONTEXT_KIND = "health_context"

#: Two drops on the same context is the smallest cluster worth asking about;
#: one is a coincidence.
HEALTH_CONTEXT_MINIMUM = 2

#: The last five drops, counted — never a calendar window (Ruling 3).
DROP_SAMPLE_SIZE = 5

#: "Low sleep" is strictly under six hours of resolved sleep.
SHORT_SLEEP_MINUTES = 6 * 60

#: The families health context may never be read without (#187).
HEALTH_CONTEXT_FAMILIES: tuple[ConsentFamily, ...] = (
    ConsentFamily.ACTIVITY_HEALTH,
    ConsentFamily.CYCLE,
)

#: Reading which blocks were dropped is planner structure, not health data.
PLANNER_FAMILY = ConsentFamily.CALENDAR_TIMETABLE

PERIOD_QUESTION = "Is that part of the pattern here?"
SHORT_SLEEP_QUESTION = "Is that the pattern here?"


def _period_statement(count: int, sample_size: int) -> str:
    return f"{count} of your last {sample_size} drops landed on a day your period was recorded."


def _short_sleep_statement(count: int, sample_size: int) -> str:
    hours = SHORT_SLEEP_MINUTES // 60
    return (
        f"{count} of your last {sample_size} drops landed on nights "
        f"with under {hours} hours' sleep."
    )


async def _recent_drop_dates(
    db: AsyncSession, user_id: str, *, tz: ZoneInfo, limit: int = DROP_SAMPLE_SIZE
) -> list[date]:
    """The user-local dates of the most recent dropped blocks, newest first.

    Count-bounded on purpose: the unit is the occurrence, not a calendar window
    (Ruling 3), so a quiet month does not erase a real two-drop cluster.
    """
    rows = await db.execute(
        select(TimeBlock.starts_at)
        .where(TimeBlock.user_id == user_id, TimeBlock.status == "cancelled")
        .order_by(TimeBlock.starts_at.desc(), TimeBlock.id.desc())
        .limit(limit)
    )
    return [to_local(starts_at, tz).date() for (starts_at,) in rows.all()]


async def _period_overlap_count(db: AsyncSession, user_id: str, drop_dates: list[date]) -> int:
    """How many drops fell on a day the health domain records a period."""
    if not drop_dates:
        return 0
    overlap = await period_overlap(db, user_id, drop_dates)
    period_days = set(overlap.overlap_dates)
    return sum(1 for day in drop_dates if day in period_days)


async def _short_sleep_drop_count(
    db: AsyncSession, user_id: str, drop_dates: list[date], *, today: date
) -> int:
    """How many drops followed a signal-eligible night under six hours.

    The night ending on local day ``D`` is the night before that day's drops,
    which is exactly the sleep domain's bucket (``SleepNight.local_date``).
    """
    inference = await read_sleep_inference(db, user_id)
    short_nights: set[date] = set()
    for night in inference.nights:
        if night.local_date > today or night.resolved is None:
            continue
        if not night.resolved.signal_eligible:
            continue
        duration = night.resolved.ends_at - night.resolved.starts_at
        if duration < timedelta(minutes=SHORT_SLEEP_MINUTES):
            short_nights.add(night.local_date)
    return sum(1 for day in drop_dates if day in short_nights)


def _signal(statement: str, question: str, *, sample_size: int) -> Signal:
    return Signal(
        kind=HEALTH_CONTEXT_KIND,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=sample_size,
        minimum=HEALTH_CONTEXT_MINIMUM,
        statement=statement,
        question=question,
        cooldown=COOLDOWN_PATTERN,
    )


async def health_context_observation(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> Signal | None:
    """At most one ``health_context`` question, or ``None``.

    Consent is checked first and each missing family returns before any health,
    sleep or planner query runs. The returned signal is ref-less: the pattern is
    one condition for this user, so one 14-day pattern cooldown governs it
    rather than a new identity for every day a drop falls on.

    ``today`` is injectable so a turn that crosses local midnight stays on one
    day; it is resolved through the clock seam only after consent passes.
    """
    for family in HEALTH_CONTEXT_FAMILIES:
        if not await may_read(db, user_id, family):
            return None
    if not await may_read(db, user_id, PLANNER_FAMILY):
        return None

    day = today if today is not None else await user_today(db, user_id)
    tz = await user_tz(db, user_id)
    drop_dates = await _recent_drop_dates(db, user_id, tz=tz)
    if len(drop_dates) < HEALTH_CONTEXT_MINIMUM:
        return None

    sample_size = len(drop_dates)
    period_count = await _period_overlap_count(db, user_id, drop_dates)
    if period_count >= HEALTH_CONTEXT_MINIMUM:
        return _signal(
            _period_statement(period_count, sample_size),
            PERIOD_QUESTION,
            sample_size=sample_size,
        )

    short_sleep_count = await _short_sleep_drop_count(db, user_id, drop_dates, today=day)
    if short_sleep_count >= HEALTH_CONTEXT_MINIMUM:
        return _signal(
            _short_sleep_statement(short_sleep_count, sample_size),
            SHORT_SLEEP_QUESTION,
            sample_size=sample_size,
        )
    return None


__all__ = [
    "HEALTH_CONTEXT_FAMILIES",
    "HEALTH_CONTEXT_KIND",
    "DROP_SAMPLE_SIZE",
    "HEALTH_CONTEXT_MINIMUM",
    "PERIOD_QUESTION",
    "SHORT_SLEEP_MINUTES",
    "SHORT_SLEEP_QUESTION",
    "health_context_observation",
]
