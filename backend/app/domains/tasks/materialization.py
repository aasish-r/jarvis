"""Lazy materialization: one ordinary task row per scheduled day (#241).

A repeat rule lives on an internal ``TaskSeries`` anchor the user never sees;
every scheduled day gets its own ordinary ``Task`` row linked through
``Task.series_id``. This module owns only that rule → rows step: it considers
dates after the series' watermark up to the user's local today, skips days that
already exist (including soft-deleted ones), copies the anchor template through
the ordinary create seam, and advances the watermark.

**Never a future row.** Materialization stops at the user's local today even when
a caller passes a later ``through``. One call considers at most
``MATERIALIZATION_CAP_DAYS`` days, and a retroactive cap (``BACKFILL_DAYS``)
drops dates older than that so reopening after a long absence cannot flood the
table; the watermark still advances, so there is no retry loop.

Every pass ends by applying the Missed rule (``auto_skip_missed_occurrences``),
so the rows a long absence backfills are closed as Missed instead of landing as a
pile of open cards. Read-triggered passes (``emit_effect=False``) declare no data
effect for either step, matching the Planner's materializer: a GET must never
start a query-invalidation loop. The hourly job passes ``emit_effect=True`` and
gets one ``tasks`` token when either step changed a row.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.recurrence import occurrence_dates
from app.core.time import today as today_helper
from app.domains.tasks.auto_skip import auto_skip_missed_occurrences
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.recurrence import series_rule
from app.domains.tasks.service import _occurrence_data, create_task

logger = logging.getLogger(__name__)

#: One call never considers more than a year of rule dates (Planner parity).
MATERIALIZATION_CAP_DAYS = 366
#: Dates older than this many days before ``through`` are dropped, never written.
BACKFILL_DAYS = 60


def _window_end(effective_start: date, through: date) -> date:
    """The last date one call considers, capped at ``MATERIALIZATION_CAP_DAYS``."""
    cap = effective_start + timedelta(days=MATERIALIZATION_CAP_DAYS)
    return min(through, cap)


async def _existing_dates(db: AsyncSession, series_id: str) -> set[date]:
    """Every date already occupied by the series.

    Deliberately *not* ``_tasks_query``: a soft-deleted occurrence still occupies
    its ``(series_id, scheduled_date)`` slot, so it must count as materialized or
    the user's deleted day would be silently re-created.
    """
    result = await db.execute(select(Task.scheduled_date).where(Task.series_id == series_id))
    return {day for day in result.scalars().all() if day is not None}


async def _materialize_series(
    db: AsyncSession, user_id: str, series: TaskSeries, through: date
) -> int:
    """Create the series' missing rows in ``(watermark, through]``; return the count."""
    effective_start = series.materialized_through
    if effective_start is None:
        effective_start = series.start_date - timedelta(days=1)
    if through <= effective_start:
        return 0

    window_end = _window_end(effective_start, through)
    dates = occurrence_dates(series_rule(series), window_end)
    dates = [day for day in dates if day > effective_start]

    # Retroactive backfill cap: a long absence writes only the recent tail, and
    # the watermark below still advances past the dropped dates.
    cutoff = through - timedelta(days=BACKFILL_DAYS)
    dates = [day for day in dates if day >= cutoff]
    series.materialized_through = window_end

    if not dates:
        await db.flush()
        return 0

    existing = await _existing_dates(db, series.id)
    created = 0
    for day in dates:
        if day in existing:
            continue
        try:
            # The unique (series_id, scheduled_date) index is the backstop for a
            # concurrent materializer; the savepoint keeps the session usable.
            async with db.begin_nested():
                await create_task(db, user_id, _occurrence_data(series, day), emit_effect=False)
        except IntegrityError:
            logger.debug("Occurrence already materialized series=%s day=%s", series.id, day)
            continue
        existing.add(day)
        created += 1

    await db.flush()
    return created


async def materialize_occurrences(
    db: AsyncSession,
    user_id: str,
    *,
    through: date | None = None,
    emit_effect: bool = False,
) -> int:
    """Materialize every active series of ``user_id`` through ``through`` (today).

    ``through`` defaults to the user's local today and is never allowed past it,
    so no future row can be created. Returns the number of task rows created. The
    Missed rule runs at the end of the pass, so backfilled old days are closed
    rather than left open. The ``tasks`` effect is declared only when
    ``emit_effect`` is true and a step changed something — never on a read path.
    """
    today_d = await today_helper(db, user_id)
    if through is None or through > today_d:
        through = today_d

    result = await db.execute(
        select(TaskSeries).where(
            TaskSeries.user_id == user_id,
            TaskSeries.ended_at.is_(None),
            TaskSeries.start_date <= through,
        )
    )
    created = 0
    for series in result.scalars().all():
        created += await _materialize_series(db, user_id, series, through)

    if created and emit_effect:
        write_effect(EffectResource.tasks)
    # Every lazy pass ends by applying the Missed rule: a long absence backfills
    # old days as Missed, not as open cards. Read-path callers pass no effect, so
    # neither step declares one; the job asks for both and gets one ``tasks`` token.
    await auto_skip_missed_occurrences(db, user_id, emit_effect=emit_effect)
    logger.debug(
        "Materialized occurrences user=%s through=%s created=%d", user_id, through, created
    )
    return created


__all__ = [
    "BACKFILL_DAYS",
    "MATERIALIZATION_CAP_DAYS",
    "materialize_occurrences",
]
