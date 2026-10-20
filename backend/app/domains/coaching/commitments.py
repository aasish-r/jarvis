"""The commitment service: one durable promise object and its resolution.

Capture is a side effect, never a step (design record §5.7): the conversation
capabilities, the slot-series/task capability hooks and the ``CommitmentCapture``
turn policy all funnel through :func:`create_commitment`. Capture is idempotent
by source — the same message or the same still-open ref never creates a second
row — so a promise made once is stored once.

``commitments`` is a leaf-domain module: it reads ``planner``/``tasks`` models
only to answer "is the linked thing already done?" and never writes their rows.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today as user_today
from app.domains.coaching.delivery_models import record_delivery_event
from app.domains.coaching.models import Commitment
from app.domains.coaching.reasons import (
    CommitmentReason,
    CommitmentStatus,
    validate_reason,
)
from app.domains.coaching.service import record_signal_outcome
from app.domains.coaching.signals import (
    COMMITMENT_DUE_SIGNAL_KIND,
    COOLDOWN_DUE_COMMITMENT,
    PRIORITY_DUE_COMMITMENT,
    Signal,
)
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

COMMITMENT_ORIGINS = ("conversation", "journal", "slot", "task")
COMMITMENT_REF_TYPES = ("task", "slot", "series", "goal")


async def _resolve_today(db: AsyncSession, user_id: str, today: date | None) -> date:
    return today if today is not None else await user_today(db, user_id)


def _default_check_back(due_at: date | None, today: date) -> date:
    """Ask the day after the promise was due; if it has no date, ask tomorrow."""
    return due_at + timedelta(days=1) if due_at is not None else today + timedelta(days=1)


def commitment_due_signal(commitment: Commitment) -> Signal:
    """The ``commitment_due`` signal for one promise.

    Built from the row rather than a detector read because the commitment *is*
    the fact: the check-back date is the due date, and the sample is one promise
    (Ruling 3 — a count you can state). The identity is the commitment id, so
    raising, ignoring and answering all land on one signal-state row.
    """
    return Signal(
        kind=COMMITMENT_DUE_SIGNAL_KIND,
        priority=PRIORITY_DUE_COMMITMENT,
        severity="info",
        sample_size=1,
        minimum=1,
        statement=commitment.what,
        question="How did it go?",
        cooldown=COOLDOWN_DUE_COMMITMENT,
        due_at=commitment.check_back_at,
        ref_type="commitment",
        ref_id=commitment.id,
    )


async def get_commitment_by_source_message(
    db: AsyncSession, user_id: str, source_message_id: str | None
) -> Commitment | None:
    if source_message_id is None:
        return None
    result = await db.execute(
        select(Commitment).where(
            Commitment.user_id == user_id,
            Commitment.source_message_id == source_message_id,
        )
    )
    return result.scalars().first()


async def _find_open_for_ref(
    db: AsyncSession, user_id: str, ref_type: str | None, ref_id: str | None
) -> Commitment | None:
    if ref_type is None or ref_id is None:
        return None
    result = await db.execute(
        select(Commitment).where(
            Commitment.user_id == user_id,
            Commitment.ref_type == ref_type,
            Commitment.ref_id == ref_id,
            Commitment.status == CommitmentStatus.open.value,
        )
    )
    return result.scalars().first()


def _validate_fields(
    *,
    what: str,
    origin: str,
    ref_type: str | None,
    ref_id: str | None,
    confidence: int | None,
) -> None:
    if not what.strip():
        raise ValueError("A commitment needs 'what' in the user's own words.")
    if origin not in COMMITMENT_ORIGINS:
        raise ValueError(f"Unknown commitment origin: {origin!r}")
    if (ref_type is None) != (ref_id is None):
        raise ValueError("ref_type and ref_id must be set together.")
    if ref_type is not None and ref_type not in COMMITMENT_REF_TYPES:
        raise ValueError(f"Unknown commitment ref_type: {ref_type!r}")
    if confidence is not None and not 1 <= confidence <= 5:
        raise ValueError("confidence must be between 1 and 5.")


async def create_commitment(
    db: AsyncSession,
    user_id: str,
    *,
    what: str,
    origin: str = "conversation",
    ref_type: str | None = None,
    ref_id: str | None = None,
    due_at: date | None = None,
    check_back_at: date | None = None,
    confidence: int | None = None,
    note: str | None = None,
    source_message_id: str | None = None,
    source_id: str | None = None,
    source_quote: str | None = None,
    source_date: date | None = None,
    today: date | None = None,
) -> Commitment:
    """Store a promise once, or update the still-open promise it refers to.

    Dedupe is deterministic and source-based: a repeated capture for the same
    ``source_message_id`` returns the existing row; a promise for a ref that is
    still open is the same promise (dates/what updated). A *resolved* ref is a
    new promise and gets a new row.
    """
    _validate_fields(
        what=what, origin=origin, ref_type=ref_type, ref_id=ref_id, confidence=confidence
    )
    resolved_today = await _resolve_today(db, user_id, today)

    existing = await get_commitment_by_source_message(db, user_id, source_message_id)
    if existing is None:
        existing = await _find_open_for_ref(db, user_id, ref_type, ref_id)
    if existing is not None:
        existing.what = what.strip()
        existing.origin = origin
        existing.due_at = due_at
        existing.check_back_at = check_back_at or _default_check_back(due_at, resolved_today)
        if existing.source_message_id is None:
            existing.source_message_id = source_message_id
        if source_id is not None:
            existing.source_id = source_id
            existing.source_quote = source_quote
            existing.source_date = source_date
        await db.flush()
        write_effect(EffectResource.coaching)
        return existing

    commitment = Commitment(
        user_id=user_id,
        what=what.strip(),
        origin=origin,
        ref_type=ref_type,
        ref_id=ref_id,
        due_at=due_at,
        check_back_at=check_back_at or _default_check_back(due_at, resolved_today),
        status=CommitmentStatus.open.value,
        confidence=confidence,
        note=note,
        source_message_id=source_message_id,
        source_id=source_id,
        source_quote=source_quote,
        source_date=source_date,
    )
    db.add(commitment)
    await db.flush()
    write_effect(EffectResource.coaching)
    logger.info(
        "Commitment captured user=%s origin=%s ref=%s/%s",
        user_id,
        origin,
        ref_type,
        ref_id,
    )
    return commitment


async def capture_from_series(
    db: AsyncSession,
    user_id: str,
    *,
    series_id: str,
    what: str,
    due_at: date,
    source_message_id: str | None = None,
) -> Commitment:
    """A recurring slot series created in planning is a promise (origin=slot)."""
    return await create_commitment(
        db,
        user_id,
        what=what,
        origin="slot",
        ref_type="series",
        ref_id=series_id,
        due_at=due_at,
        source_message_id=source_message_id,
    )


async def capture_from_task(
    db: AsyncSession,
    user_id: str,
    *,
    task_id: str,
    what: str,
    due_at: date,
    source_message_id: str | None = None,
) -> Commitment:
    """A task scheduled for a date is a promise (origin=task)."""
    return await create_commitment(
        db,
        user_id,
        what=what,
        origin="task",
        ref_type="task",
        ref_id=task_id,
        due_at=due_at,
        source_message_id=source_message_id,
    )


async def get_commitment(db: AsyncSession, user_id: str, commitment_id: str) -> Commitment | None:
    result = await db.execute(
        select(Commitment).where(Commitment.user_id == user_id, Commitment.id == commitment_id)
    )
    return result.scalar_one_or_none()


async def resolve_commitment(
    db: AsyncSession,
    user_id: str,
    commitment_id: str,
    *,
    status: str | CommitmentStatus,
    reason: str | CommitmentReason | None = None,
    note: str | None = None,
    replaced_by: str | None = None,
) -> Commitment:
    """Close an open promise with a terminal status and its reason.

    A promise is resolved exactly once, and a reason is required whenever the
    status is not ``kept`` (design record §5.11/§5.7). ``replaced_by`` records
    the promise that superseded this one when the reason is ``replaced``.
    """
    resolved_status = CommitmentStatus(status)
    if resolved_status is CommitmentStatus.open:
        raise ValueError("A commitment resolves to kept, moved or dropped.")
    validate_reason(resolved_status, reason)

    commitment = await get_commitment(db, user_id, commitment_id)
    if commitment is None:
        raise ValueError(f"Commitment '{commitment_id}' was not found.")
    if commitment.status != CommitmentStatus.open.value:
        raise ValueError("That commitment is already resolved.")

    commitment.status = resolved_status.value
    commitment.reason = CommitmentReason(reason).value if reason is not None else None
    if note is not None:
        commitment.note = note
    if replaced_by is not None:
        commitment.replaced_by = replaced_by
    await db.flush()
    write_effect(EffectResource.coaching)
    await _record_answer(db, user_id, commitment, resolved_status)
    return commitment


async def _record_answer(
    db: AsyncSession, user_id: str, commitment: Commitment, status: CommitmentStatus
) -> None:
    """Instrument an answer and feed it back into the signal framework.

    Resolving is the one place an answer exists, so it is the one place the
    delivery metric and the signal outcome are written. ``changed`` is the
    subset of answers that altered the plan (``moved``/``dropped``); the
    framework's outcome is the terminal status itself, so an answered signal
    restores its nominal delivery tier instead of decaying.
    """
    await record_delivery_event(
        db,
        user_id,
        kind=COMMITMENT_DUE_SIGNAL_KIND,
        event="answered",
        ref_type="commitment",
        ref_id=commitment.id,
    )
    if status in (CommitmentStatus.moved, CommitmentStatus.dropped):
        await record_delivery_event(
            db,
            user_id,
            kind=COMMITMENT_DUE_SIGNAL_KIND,
            event="changed",
            ref_type="commitment",
            ref_id=commitment.id,
        )
    await record_signal_outcome(db, user_id, commitment_due_signal(commitment), status.value)


async def resolve_from_ref(
    db: AsyncSession, user_id: str, *, ref_type: str, ref_id: str
) -> list[Commitment]:
    """The one resolver rule: completing the linked thing keeps the promise.

    The disposition reason is copied here once Slice 2 stores dispositions
    (#182); today a completion is an unambiguous ``kept``.
    """
    result = await db.execute(
        select(Commitment).where(
            Commitment.user_id == user_id,
            Commitment.ref_type == ref_type,
            Commitment.ref_id == ref_id,
            Commitment.status == CommitmentStatus.open.value,
        )
    )
    commitments = list(result.scalars().all())
    for commitment in commitments:
        commitment.status = CommitmentStatus.kept.value
        commitment.reason = None
    if commitments:
        await db.flush()
        write_effect(EffectResource.coaching)
    return commitments


async def _resolved_ref_ids(
    db: AsyncSession, user_id: str, commitments: list[Commitment]
) -> tuple[set[str], set[str]]:
    task_ids = {c.ref_id for c in commitments if c.ref_type == "task" and c.ref_id}
    slot_ids = {c.ref_id for c in commitments if c.ref_type == "slot" and c.ref_id}
    done_tasks: set[str] = set()
    done_slots: set[str] = set()
    if task_ids:
        rows = await db.execute(
            select(Task.id).where(
                Task.user_id == user_id,
                Task.id.in_(task_ids),
                Task.status == "done",
            )
        )
        done_tasks = {row[0] for row in rows.all()}
    if slot_ids:
        rows = await db.execute(
            select(TimeBlock.id).where(
                TimeBlock.user_id == user_id,
                TimeBlock.id.in_(slot_ids),
                TimeBlock.status == "done",
            )
        )
        done_slots = {row[0] for row in rows.all()}
    return done_tasks, done_slots


async def open_commitments_in_week(
    db: AsyncSession, user_id: str, week_start: date, week_end: date
) -> list[Commitment]:
    """Open promises that belong to one user-local week (#189).

    "Belongs to the week" is the promise's own date: ``due_at`` when it has one,
    otherwise the ``check_back_at`` the coach would raise it on. Only ``open``
    rows count — a kept/moved/dropped promise is resolved and must not reappear
    as if it were still owed. This is the read the weekly summary exposes as
    ``promises``; the stored JSON column is history, not a second source.
    """
    result = await db.execute(
        select(Commitment)
        .where(
            Commitment.user_id == user_id,
            Commitment.status == CommitmentStatus.open.value,
            or_(
                and_(
                    Commitment.due_at.is_not(None),
                    Commitment.due_at >= week_start,
                    Commitment.due_at <= week_end,
                ),
                and_(
                    Commitment.due_at.is_(None),
                    Commitment.check_back_at >= week_start,
                    Commitment.check_back_at <= week_end,
                ),
            ),
        )
        .order_by(Commitment.check_back_at.asc(), Commitment.created_at.asc())
    )
    return list(result.scalars().all())


async def due_commitments(db: AsyncSession, user_id: str, on: date) -> list[Commitment]:
    """Open promises whose check-back has arrived, never one whose ref is done.

    This is the read the delivery signal (#183) will consume; the last rule is
    the guard that a ref completed without the resolver hook still never raises.
    """
    result = await db.execute(
        select(Commitment)
        .where(
            Commitment.user_id == user_id,
            Commitment.status == CommitmentStatus.open.value,
            Commitment.check_back_at <= on,
        )
        .order_by(Commitment.check_back_at.asc(), Commitment.created_at.asc())
    )
    candidates = list(result.scalars().all())
    done_tasks, done_slots = await _resolved_ref_ids(db, user_id, candidates)
    return [
        commitment
        for commitment in candidates
        if not (
            (commitment.ref_type == "task" and commitment.ref_id in done_tasks)
            or (commitment.ref_type == "slot" and commitment.ref_id in done_slots)
        )
    ]
