from datetime import UTC, datetime, timedelta

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram.pending_actions_models import PendingTelegramAction


async def create(
    db: AsyncSession,
    *,
    user_id: str,
    payload: dict,
    staged_attachment_ids: list[str],
    chat_id: str,
    telegram_message_id: int,
    ttl_seconds: int = 3600,
) -> PendingTelegramAction:
    p = PendingTelegramAction(
        user_id=user_id,
        payload=payload,
        staged_attachment_ids=staged_attachment_ids,
        chat_id=chat_id,
        telegram_message_id=telegram_message_id,
        expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
    )
    db.add(p)
    await db.flush()
    return p


async def get(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    result = await db.execute(
        select(PendingTelegramAction).where(PendingTelegramAction.id == pending_id)
    )
    return result.scalar_one_or_none()


async def get_active(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    p = await get(db, pending_id)
    if p is None:
        return None
    expires = p.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        return None
    return p


async def delete(db: AsyncSession, pending_id: str) -> None:
    await db.execute(sa_delete(PendingTelegramAction).where(PendingTelegramAction.id == pending_id))
    await db.flush()
