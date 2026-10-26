from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

# The statuses that mean "the user still owes this task". Shared with the
# duplicate check so both candidate queries can never drift apart.
ACTIVE_TASK_STATUSES = ("pending_review", "confirmed", "scheduled", "in_progress")

# How long a closed task stays a duplicate-check candidate: re-mentioning last
# week's finished chore must not silently recreate it.
TASK_DUPLICATE_LOOKBACK_DAYS = 30


async def get_active_tasks_context(
    db: AsyncSession, user_id: str, *, limit: int = 50
) -> list[dict]:
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.status.in_(ACTIVE_TASK_STATUSES))
        .order_by(Task.updated_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": t.id,
            "title": t.title,
            "status": t.status,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "scheduled_date": t.scheduled_date.isoformat() if t.scheduled_date else None,
        }
        for t in result.scalars().all()
    ]


async def get_duplicate_check_tasks_context(
    db: AsyncSession, user_id: str, *, limit: int = 50
) -> list[dict]:
    """Tasks a journal extraction may duplicate: active **and recently completed**.

    The extraction prompt's ``task_action`` context is deliberately active-only
    (you cannot mutate a finished task), but the duplicate judge must also see
    work the user completed in the lookback window — otherwise the same chore
    mentioned a week after completion is re-created as a new task. A normally
    skipped task is not a candidate (the user chose to drop it). The caller
    passes this to the judge only, never to the extraction prompt.
    """
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import or_

    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=TASK_DUPLICATE_LOOKBACK_DAYS)
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            or_(Task.status.in_(ACTIVE_TASK_STATUSES), Task.completed_at >= cutoff),
        )
        .order_by(Task.updated_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": t.id,
            "reference_number": t.reference_number,
            "title": t.title,
            "status": t.status,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "scheduled_date": t.scheduled_date.isoformat() if t.scheduled_date else None,
        }
        for t in result.scalars().all()
    ]
