"""Milestones unified feed: PR workouts + fitness_milestone events."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.events.models import GenericEvent
from app.domains.fitness.models import PhysicalFitnessLog


async def list_milestones(db: AsyncSession, user_id: str, limit: int = 20) -> list[dict]:
    workouts = (
        (
            await db.execute(
                select(PhysicalFitnessLog)
                .where(
                    PhysicalFitnessLog.user_id == user_id,
                    PhysicalFitnessLog.is_milestone.is_(True),
                    PhysicalFitnessLog.status == "confirmed",
                )
                .order_by(PhysicalFitnessLog.date.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    events = (
        (
            await db.execute(
                select(GenericEvent)
                .where(
                    GenericEvent.user_id == user_id,
                    GenericEvent.event_type == "fitness_milestone",
                    GenericEvent.status == "confirmed",
                )
                .order_by(GenericEvent.date.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )

    feed = [
        {
            "id": w.id,
            "kind": "workout",
            "date": w.date.isoformat(),
            "title": w.exercise_name or "Personal best",
            "detail": f"{w.value} {w.unit}" if w.value else None,
            "source": "physical_fitness_logs",
        }
        for w in workouts
    ] + [
        {
            "id": e.id,
            "kind": "event",
            "date": e.date.isoformat(),
            "title": e.title,
            "detail": (e.data or {}).get("notes"),
            "source": "generic_events",
        }
        for e in events
    ]
    feed.sort(key=lambda m: m["date"], reverse=True)
    return feed[:limit]
