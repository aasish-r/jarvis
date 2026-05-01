from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.suggestions.models import Suggestion


async def list_pending(db: AsyncSession, user_id: str) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion)
        .where(Suggestion.user_id == user_id, Suggestion.status == "pending")
        .order_by(Suggestion.created_at.desc())
    )
    return list(result.scalars().all())


async def count_pending(db: AsyncSession, user_id: str) -> int:
    suggestions = await list_pending(db, user_id)
    return len(suggestions)


async def get_suggestion(db: AsyncSession, user_id: str, suggestion_id: str) -> Suggestion | None:
    result = await db.execute(
        select(Suggestion).where(Suggestion.id == suggestion_id, Suggestion.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_suggestion(db: AsyncSession, user_id: str, data: dict) -> Suggestion:
    suggestion = Suggestion(user_id=user_id, **data)
    db.add(suggestion)
    await db.flush()
    return suggestion


async def update_suggestion(db: AsyncSession, suggestion: Suggestion, data: dict) -> Suggestion:
    for key, value in data.items():
        setattr(suggestion, key, value)
    await db.flush()
    await db.refresh(suggestion)
    return suggestion


async def dismiss_suggestion(db: AsyncSession, suggestion: Suggestion) -> None:
    suggestion.status = "dismissed"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()


async def dismiss_by_input_source(db: AsyncSession, user_id: str, input_source_id: str) -> int:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.input_source_id == input_source_id,
            Suggestion.status == "pending",
        )
    )
    suggestions = list(result.scalars().all())
    for s in suggestions:
        s.status = "dismissed"
        s.resolved_at = datetime.now(UTC)
    await db.flush()
    return len(suggestions)


async def bulk_action(db: AsyncSession, user_id: str, actions: list[dict]) -> int:
    processed = 0
    for action_data in actions:
        suggestion = await get_suggestion(db, user_id, action_data["id"])
        if not suggestion or suggestion.status != "pending":
            continue
        if action_data["action"] == "dismiss":
            await dismiss_suggestion(db, suggestion)
            processed += 1
        elif action_data["action"] == "approve":
            suggestion.status = "approved"
            suggestion.resolved_at = datetime.now(UTC)
            await db.flush()
            processed += 1
    return processed
