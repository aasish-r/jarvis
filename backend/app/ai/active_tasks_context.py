from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

_ACTIVE_STATUSES = ("pending_review", "confirmed", "scheduled", "in_progress")


async def get_active_tasks_context(
    db: AsyncSession, user_id: str, *, limit: int = 50
) -> list[dict]:
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.status.in_(_ACTIVE_STATUSES))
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
