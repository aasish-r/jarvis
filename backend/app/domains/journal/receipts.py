"""Extraction receipts for journal auto-writes: record, read, and undo.

The Journal extraction materializer auto-commits confident items through the
suggestions domain, which is a *separate* write path from the Assistant's trust
spine (ADR-0026) and therefore used to leave nothing behind when it created a
task, meal, sleep log or goal progress: the user could not see what was added
and had no way to take it back. This module owns the compensating book for that
path:

* exactly **one** receipt per extraction run that created records (never one per
  item), recording the created row refs and counting — not listing — the
  pending suggestions the same run staged;
* the active receipt the Journal read renders (``auto_added``); and
* the undo, which reverses the created rows **through their owning domain
  services** (the same delete seams the product uses) and reports each item
  honestly instead of force-deleting work the user has since edited or
  completed.

Staged suggestions are deliberately out of scope: they are the user's to
approve or dismiss, so a receipt counts them and never resolves the bell.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.journal.models import RECEIPT_SOURCE_JOURNAL, ExtractionReceipt

logger = logging.getLogger(__name__)

# The receipt entity vocabulary. ``entity_type`` names the *kind of record* the
# extraction created, not the suggestion type that produced it: a
# ``fitness_milestone`` becomes an event, and an orphaned ``goal_progress``
# becomes a reflection event, so undo must resolve the row it actually wrote.
TASK = "task"
WORKOUT = "workout"
MEAL = "meal"
WEIGHT = "weight"
SLEEP = "sleep"
MENTAL = "mental"
EVENT = "event"
GOAL_PROGRESS = "goal_progress"
LEARNING = "learning"
LEARNING_EVIDENCE = "learning_evidence"
HEALTH = "health"

# Per-item undo outcomes.
REMOVED = "removed"
KEPT = "kept"
MISSING = "missing"
UNSUPPORTED = "unsupported"


def entity_type_for_record(record: object) -> str | None:
    """Classify one materialized row by the receipt's entity vocabulary."""
    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.fitness.weight_models import WeightLog
    from app.domains.goals.models import GoalProgress
    from app.domains.health.models import HealthOccurrence
    from app.domains.learnings.models import Learning, LearningEvidence
    from app.domains.mental.models import MentalFitnessLog
    from app.domains.nutrition.models import NutritionLog
    from app.domains.sleep.models import SleepLog
    from app.domains.tasks.models import Task

    for model, kind in (
        (Task, TASK),
        (PhysicalFitnessLog, WORKOUT),
        (NutritionLog, MEAL),
        (WeightLog, WEIGHT),
        (SleepLog, SLEEP),
        (MentalFitnessLog, MENTAL),
        (GenericEvent, EVENT),
        (GoalProgress, GOAL_PROGRESS),
        (LearningEvidence, LEARNING_EVIDENCE),
        (Learning, LEARNING),
        (HealthOccurrence, HEALTH),
    ):
        if isinstance(record, model):
            return kind
    return None


def source_ref(record: object) -> str | None:
    """The input-source a materialized row hangs off, if it has one."""
    for attr in ("source_journal_id", "input_source_id", "source_id"):
        if hasattr(record, attr):
            return getattr(record, attr)
    return None


def created_item(record: object, label: str) -> dict | None:
    """The receipt item for one created row, or ``None`` when it has no kind."""
    entity_type = entity_type_for_record(record)
    entity_id = getattr(record, "id", None)
    if entity_type is None or not entity_id:
        return None
    return {"entity_type": entity_type, "entity_id": entity_id, "label": label}


async def create_receipt(
    db: AsyncSession,
    user_id: str,
    input_source_id: str,
    *,
    items: list[dict],
    suggestion_count: int,
) -> ExtractionReceipt:
    """Persist the one receipt for an extraction run that created records."""
    receipt = ExtractionReceipt(
        user_id=user_id,
        source=RECEIPT_SOURCE_JOURNAL,
        input_source_id=input_source_id,
        items=list(items),
        suggestion_count=suggestion_count,
        # Explicit timestamp rather than the column default: two runs can land
        # in the same wall-clock second, and the read picks the newest receipt.
        created_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(receipt)
    await db.flush()
    logger.info(
        "Journal extraction receipt id=%s entry=%s user=%s created=%d suggestions=%d",
        receipt.id,
        input_source_id,
        user_id,
        len(items),
        suggestion_count,
    )
    return receipt


async def get_active_receipt(
    db: AsyncSession, user_id: str, input_source_id: str
) -> ExtractionReceipt | None:
    """The newest receipt for an entry that has not been undone, if any."""
    return await db.scalar(
        select(ExtractionReceipt)
        .where(
            ExtractionReceipt.user_id == user_id,
            ExtractionReceipt.input_source_id == input_source_id,
            ExtractionReceipt.source == RECEIPT_SOURCE_JOURNAL,
            ExtractionReceipt.undone_at.is_(None),
        )
        .order_by(ExtractionReceipt.created_at.desc())
        .limit(1)
    )


async def get_receipt(db: AsyncSession, user_id: str, receipt_id: str) -> ExtractionReceipt | None:
    """Load a receipt owned by ``user_id``; another user's id reads as missing."""
    return await db.scalar(
        select(ExtractionReceipt).where(
            ExtractionReceipt.id == receipt_id,
            ExtractionReceipt.user_id == user_id,
        )
    )


def receipt_payload(receipt: ExtractionReceipt) -> dict:
    """The journal read's ``auto_added`` summary for one active receipt."""
    items = receipt.items or []
    return {
        "receipt_id": receipt.id,
        "count": len(items),
        "items": items,
        "suggestion_count": receipt.suggestion_count,
    }


@dataclass(frozen=True)
class UndoItemResult:
    entity_type: str
    entity_id: str
    label: str
    status: str
    detail: str | None = None


@dataclass(frozen=True)
class ReceiptUndoOutcome:
    receipt_id: str
    already_undone: bool
    items: list[UndoItemResult]


UndoHandler = Callable[[AsyncSession, str, str, dict], Awaitable[tuple[str, str | None]]]


def _edited(record: object) -> bool:
    """True when the row changed after it was created.

    Every materializer that creates a row flushes it untouched, so its
    ``updated_at`` equals ``created_at``; a later update (the user renaming a
    task, correcting a meal) bumps only ``updated_at``. The comparison is the
    cheapest honest signal that the row is now the user's, not the receipt's.
    """
    created = getattr(record, "created_at", None)
    updated = getattr(record, "updated_at", None)
    if created is None or updated is None:
        return False
    return updated > created


async def _load_owned(db: AsyncSession, model, user_id: str, entity_id: str):
    return await db.scalar(select(model).where(model.id == entity_id, model.user_id == user_id))


def _measurement_handler(model, delete) -> UndoHandler:
    """A record whose only undo guard is "the user has not touched it"."""

    async def handler(
        db: AsyncSession, user_id: str, _source_id: str, item: dict
    ) -> tuple[str, str | None]:
        record = await _load_owned(db, model, user_id, item["entity_id"])
        if record is None:
            return MISSING, "already gone"
        if _edited(record):
            return KEPT, "edited since"
        await delete(db, record)
        return REMOVED, None

    return handler


async def _undo_task(
    db: AsyncSession, user_id: str, _source_id: str, item: dict
) -> tuple[str, str | None]:
    from app.domains.tasks.models import Task

    task = await _load_owned(db, Task, user_id, item["entity_id"])
    if task is None or task.deleted_at is not None:
        return MISSING, "already deleted"
    # A completed task is the user's outcome, not extraction noise: completing
    # it is a deliberate act, and deleting it would erase a real win.
    if task.status == "done" or task.completed_at is not None:
        return KEPT, "completed"
    if _edited(task):
        return KEPT, "edited since"
    from app.domains.tasks.service import delete_task

    await delete_task(db, task)
    return REMOVED, None


async def _undo_learning(
    db: AsyncSession, user_id: str, source_id: str, item: dict
) -> tuple[str, str | None]:
    from app.domains.learnings.models import Learning, LearningEvidence

    learning = await _load_owned(db, Learning, user_id, item["entity_id"])
    if learning is None:
        return MISSING, "already gone"
    if _edited(learning):
        return KEPT, "edited since"
    # Evidence the user attached themselves is not part of this receipt.
    foreign_evidence = await db.scalar(
        select(func.count())
        .select_from(LearningEvidence)
        .where(
            LearningEvidence.learning_id == learning.id,
            func.coalesce(LearningEvidence.input_source_id, "") != source_id,
        )
    )
    if foreign_evidence:
        return KEPT, "has your own evidence"
    await db.delete(learning)
    await db.flush()
    write_effect(EffectResource.learnings)
    return REMOVED, None


async def _undo_learning_evidence(
    db: AsyncSession, user_id: str, _source_id: str, item: dict
) -> tuple[str, str | None]:
    from app.domains.learnings.models import LearningEvidence
    from app.domains.learnings.service import delete_evidence

    evidence = await _load_owned(db, LearningEvidence, user_id, item["entity_id"])
    if evidence is None:
        return MISSING, "already gone"
    await delete_evidence(db, evidence)
    return REMOVED, None


async def _undo_health(
    db: AsyncSession, user_id: str, _source_id: str, item: dict
) -> tuple[str, str | None]:
    from app.domains.health.models import HealthOccurrence, HealthOccurrenceAttachment
    from app.domains.health.service import (
        CannotWriteThroughMergedIssueError,
        delete_occurrence,
    )

    occurrence = await _load_owned(db, HealthOccurrence, user_id, item["entity_id"])
    if occurrence is None:
        return MISSING, "already gone"
    if _edited(occurrence):
        return KEPT, "edited since"
    attachments = await db.scalar(
        select(func.count())
        .select_from(HealthOccurrenceAttachment)
        .where(HealthOccurrenceAttachment.occurrence_id == occurrence.id)
    )
    if attachments:
        return KEPT, "has attachments"
    try:
        await delete_occurrence(db, owner_id=user_id, occurrence_id=occurrence.id)
    except CannotWriteThroughMergedIssueError:
        return KEPT, "issue was merged"
    return REMOVED, None


async def _delete_event(db: AsyncSession, record: object) -> None:
    await db.delete(record)
    await db.flush()
    write_effect(EffectResource.events)


async def _delete_goal_progress(db: AsyncSession, record: object) -> None:
    await db.delete(record)
    await db.flush()
    write_effect(EffectResource.progress)


def _build_handlers() -> dict[str, UndoHandler]:
    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.fitness.service import delete_fitness_log
    from app.domains.fitness.weight_models import WeightLog
    from app.domains.fitness.weight_service import delete_weight_log
    from app.domains.goals.models import GoalProgress
    from app.domains.mental.models import MentalFitnessLog
    from app.domains.mental.service import delete_mental_log
    from app.domains.nutrition.models import NutritionLog
    from app.domains.nutrition.service import delete_nutrition_log
    from app.domains.sleep.models import SleepLog
    from app.domains.sleep.service import delete_sleep_log

    return {
        TASK: _undo_task,
        WORKOUT: _measurement_handler(PhysicalFitnessLog, delete_fitness_log),
        MEAL: _measurement_handler(NutritionLog, delete_nutrition_log),
        WEIGHT: _measurement_handler(WeightLog, delete_weight_log),
        SLEEP: _measurement_handler(SleepLog, delete_sleep_log),
        MENTAL: _measurement_handler(MentalFitnessLog, delete_mental_log),
        EVENT: _measurement_handler(GenericEvent, _delete_event),
        GOAL_PROGRESS: _measurement_handler(GoalProgress, _delete_goal_progress),
        LEARNING: _undo_learning,
        LEARNING_EVIDENCE: _undo_learning_evidence,
        HEALTH: _undo_health,
    }


async def undo_receipt(
    db: AsyncSession, user_id: str, receipt_id: str
) -> ReceiptUndoOutcome | None:
    """Reverse one receipt's created rows, honestly, for an owned receipt.

    Returns ``None`` when the receipt does not exist for this user (another
    user's receipt is indistinguishable from a missing one), and an
    ``already_undone`` outcome when it was undone before — the route is
    idempotent rather than destructive on a second call.
    """
    receipt = await get_receipt(db, user_id, receipt_id)
    if receipt is None:
        return None
    if receipt.undone_at is not None:
        return ReceiptUndoOutcome(receipt_id=receipt.id, already_undone=True, items=[])

    handlers = _build_handlers()
    results: list[UndoItemResult] = []
    for raw_item in receipt.items or []:
        item = dict(raw_item or {})
        entity_type = str(item.get("entity_type") or "")
        entity_id = str(item.get("entity_id") or "")
        label = str(item.get("label") or "")
        handler = handlers.get(entity_type)
        if handler is None:
            status, detail = UNSUPPORTED, "no undo for this item type"
        else:
            status, detail = await handler(db, user_id, receipt.input_source_id, item)
        results.append(
            UndoItemResult(
                entity_type=entity_type,
                entity_id=entity_id,
                label=label,
                status=status,
                detail=detail,
            )
        )

    receipt.undone_at = datetime.now(UTC).replace(tzinfo=None)
    await db.flush()
    write_effect(EffectResource.journal)
    removed = sum(1 for result in results if result.status == REMOVED)
    logger.info(
        "Journal extraction receipt undone id=%s entry=%s user=%s removed=%d/%d",
        receipt.id,
        receipt.input_source_id,
        user_id,
        removed,
        len(results),
    )
    return ReceiptUndoOutcome(receipt_id=receipt.id, already_undone=False, items=results)
