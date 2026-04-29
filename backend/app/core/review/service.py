from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.events.models import GenericEvent
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.tasks.models import Task

TABLE_MAP = {
    "tasks": Task,
    "fitness": PhysicalFitnessLog,
    "nutrition": NutritionLog,
    "sleep": SleepLog,
    "mental": MentalFitnessLog,
    "events": GenericEvent,
}


def serialize_row(row) -> dict:
    """Convert SQLAlchemy row to dict with all columns"""
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


async def list_pending(db: AsyncSession, user_id: str) -> dict:
    """Query all domains for pending_review items and group by domain"""
    result = {
        "tasks": [],
        "fitness": [],
        "nutrition": [],
        "sleep": [],
        "mental": [],
        "events": [],
    }

    # Query tasks
    tasks_result = await db.execute(
        select(Task).where(Task.user_id == user_id, Task.status == "pending_review")
    )
    result["tasks"] = [serialize_row(task) for task in tasks_result.scalars().all()]

    # Query fitness
    fitness_result = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id, PhysicalFitnessLog.status == "pending_review"
        )
    )
    result["fitness"] = [serialize_row(log) for log in fitness_result.scalars().all()]

    # Query nutrition
    nutrition_result = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id, NutritionLog.status == "pending_review"
        )
    )
    result["nutrition"] = [serialize_row(log) for log in nutrition_result.scalars().all()]

    # Query sleep
    sleep_result = await db.execute(
        select(SleepLog).where(SleepLog.user_id == user_id, SleepLog.status == "pending_review")
    )
    result["sleep"] = [serialize_row(log) for log in sleep_result.scalars().all()]

    # Query mental
    mental_result = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.user_id == user_id, MentalFitnessLog.status == "pending_review"
        )
    )
    result["mental"] = [serialize_row(log) for log in mental_result.scalars().all()]

    # Query events
    events_result = await db.execute(
        select(GenericEvent).where(
            GenericEvent.user_id == user_id, GenericEvent.status == "pending_review"
        )
    )
    result["events"] = [serialize_row(event) for event in events_result.scalars().all()]

    return result


async def bulk_action(db: AsyncSession, user_id: str, actions: list) -> int:
    """Apply bulk actions to various tables and return count of processed items"""
    processed = 0

    for action_data in actions:
        table_name = action_data["table"]
        item_id = action_data["id"]
        action = action_data["action"]
        edits = action_data.get("edits", {})

        if table_name not in TABLE_MAP:
            continue

        model = TABLE_MAP[table_name]

        # Get the record
        result = await db.execute(
            select(model).where(model.id == item_id, model.user_id == user_id)
        )
        item = result.scalar_one_or_none()

        if not item:
            continue

        # Apply the action
        if action == "confirm":
            item.status = "confirmed"
        elif action == "reject":
            item.status = "rejected"
        elif action == "edit":
            # Apply edits first
            for key, value in edits.items():
                if hasattr(item, key):
                    setattr(item, key, value)
            # Then confirm
            item.status = "confirmed"

        processed += 1

    await db.flush()
    return processed
