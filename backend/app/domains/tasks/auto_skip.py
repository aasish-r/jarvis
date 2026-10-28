"""The "Missed" rule: close an unmarked recurring occurrence after its grace (#247).

An occurrence left unmarked for ``GRACE_DAYS`` full days is closed by the system:
``status = "skipped"`` with the provenance timestamp ``auto_skipped_at`` set, any
pending reminder cancelled, and a ``TaskEvent`` whose reason and metadata record
that the *system* made the call. This is the deliberate, narrow exception to the
no-machine-guess rule (ADR-0034): **only** rule-created occurrences are eligible
(``series_id IS NOT NULL``), never a one-off task, and a user's own skip keeps
``auto_skipped_at`` NULL so reads can label it "Skipped" rather than "Missed".

The status vocabulary is unchanged — there is no ``missed`` status. "Missed" is
derived from the timestamp (``Task.missed``), which is what reads expose.

**Effect parity with the materializer.** Callers on a read path pass
``emit_effect=False`` (the default) so a GET never declares a data effect; the
hourly job passes ``emit_effect=True`` and gets the ``tasks`` effect exactly when
this pass changed a row.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today as today_helper
from app.domains.tasks.models import Task
from app.domains.tasks.service import apply_status_transition, sync_task_notifications

logger = logging.getLogger(__name__)

#: Full days an occurrence stays open past its scheduled day before it is Missed.
GRACE_DAYS = 2
#: The task-history reason the auto-skip event records (shown as "no entry within 2 days").
AUTO_SKIP_REASON = "not marked within 2 days"

#: Statuses the system must never overwrite: the user already resolved the day.
_RESOLVED_STATUSES = ("done", "skipped")

#: How far back the day surface derives its quiet Missed/owed evidence. A week
#: is long enough that a missed day does not vanish the moment it closes, and
#: short enough that the line stays about the present.
EVIDENCE_WINDOW_DAYS = 7


@dataclass(frozen=True)
class MissedEvidence:
    """Derived evidence for one recurring series on the day surface.

    No status, row or score is added: ``missed`` counts the occurrences the
    system already closed with its provenance stamp inside the recent window, and
    ``owed`` counts the occurrences that are still open past their day (in the
    grace window or waiting for the next pass). The board renders them as one
    quiet line where the item would have been.
    """

    series_id: str
    title: str
    missed: int
    owed: int
    last_missed_on: date | None = None


async def missed_evidence(
    db: AsyncSession,
    user_id: str,
    *,
    day: date,
    window_days: int = EVIDENCE_WINDOW_DAYS,
) -> list[MissedEvidence]:
    """The recent Missed/owed evidence for the user's recurring tasks.

    Derived from the occurrence rows themselves (ADR-0038's provenance for a
    system close, and the ordinary open status for an owed day); nothing is
    written. Soft-deleted occurrences are not evidence, and a one-off task is
    never eligible because it is not a series day.
    """
    window_start = day - timedelta(days=window_days)
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.series_id.is_not(None),
            Task.deleted_at.is_(None),
            Task.scheduled_date.is_not(None),
            Task.scheduled_date >= window_start,
            Task.scheduled_date <= day,
        )
    )
    by_series: dict[str, list[Task]] = defaultdict(list)
    for row in result.scalars().all():
        by_series[row.series_id].append(row)

    evidence: list[MissedEvidence] = []
    for series_id, rows in by_series.items():
        missed_rows = [
            row for row in rows if row.status == "skipped" and row.auto_skipped_at is not None
        ]
        owed_rows = [
            row
            for row in rows
            if row.status not in _RESOLVED_STATUSES and (row.scheduled_date or day) < day
        ]
        if not missed_rows and not owed_rows:
            continue
        series = rows[0].series  # eagerly loaded by the Task relationship
        evidence.append(
            MissedEvidence(
                series_id=series_id,
                title=series.title if series is not None else rows[0].title,
                missed=len(missed_rows),
                owed=len(owed_rows),
                last_missed_on=max(
                    (row.scheduled_date for row in missed_rows if row.scheduled_date is not None),
                    default=None,
                ),
            )
        )
    # Most recently missed first, then by title, so the line is stable.
    evidence.sort(
        key=lambda entry: (entry.last_missed_on or date.min, entry.title),
        reverse=True,
    )
    return evidence


async def auto_skip_missed_occurrences(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime | None = None,
    emit_effect: bool = False,
) -> int:
    """Close ``user_id``'s open occurrences that have used up the grace window.

    Eligible rows are rule-created (``series_id`` set), not soft-deleted, still
    open, and dated on or before the user's local today minus ``GRACE_DAYS`` —
    so Monday's occurrence is open on Monday and Tuesday and Missed on
    Wednesday. Each closed row gets ``status = "skipped"``, the ``now``
    provenance instant, its pending task reminder cancelled, and one auto-skip
    ``TaskEvent``. Returns the number of rows changed.

    Idempotent: a second pass finds nothing open and changes nothing. The
    ``tasks`` effect is declared only when ``emit_effect`` is true *and* at least
    one row changed; the default is the read path (no effect token).
    """
    instant = now or datetime.now(UTC)
    cutoff = await today_helper(db, user_id) - timedelta(days=GRACE_DAYS)
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            # Only rule-created occurrences are ever eligible; one-off tasks keep
            # the existing no-machine-guess behavior exactly.
            Task.series_id.is_not(None),
            Task.deleted_at.is_(None),
            Task.status.not_in(_RESOLVED_STATUSES),
            # Occurrences are always dated; a NULL date can never be <= cutoff.
            Task.scheduled_date <= cutoff,
        )
    )
    occurrences = list(result.scalars().all())

    for occurrence in occurrences:
        # The shared status rule writes the close and its transition event; the
        # system close then stamps the provenance the reads derive "Missed" from.
        await apply_status_transition(
            db,
            occurrence,
            "skipped",
            reason=AUTO_SKIP_REASON,
            metadata={"auto_skipped": True},
        )
        occurrence.auto_skipped_at = instant
        await db.flush()
        # Skipped is reminder-inactive, so this cancels the occurrence's pending
        # reminder and schedules none, through the ordinary reminder seam.
        await sync_task_notifications(db, occurrence)

    if occurrences and emit_effect:
        write_effect(EffectResource.tasks)
    logger.debug("Auto-skipped missed occurrences user=%s count=%d", user_id, len(occurrences))
    return len(occurrences)


__all__ = [
    "AUTO_SKIP_REASON",
    "EVIDENCE_WINDOW_DAYS",
    "GRACE_DAYS",
    "MissedEvidence",
    "auto_skip_missed_occurrences",
    "missed_evidence",
]
