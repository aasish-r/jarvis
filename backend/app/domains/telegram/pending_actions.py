from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pending import PendingStore
from app.domains.telegram.pending_actions_models import PendingTelegramAction

PENDING_ACTION_TTL_SECONDS = 3600

# The Telegram disambiguation flow shares the core pending store.
_pending_store = PendingStore(PendingTelegramAction, ttl_seconds=PENDING_ACTION_TTL_SECONDS)


async def create(
    db: AsyncSession,
    *,
    user_id: str,
    payload: dict,
    staged_attachment_ids: list[str],
    chat_id: str,
    telegram_message_id: int,
    ttl_seconds: int = PENDING_ACTION_TTL_SECONDS,
) -> PendingTelegramAction:
    return await _pending_store.create(
        db,
        user_id=user_id,
        ttl_seconds=ttl_seconds,
        payload=payload,
        staged_attachment_ids=staged_attachment_ids,
        chat_id=chat_id,
        telegram_message_id=telegram_message_id,
    )


async def get(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    return await _pending_store.get(db, pending_id)


async def get_active(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    return await _pending_store.get_active(db, pending_id)


async def delete(db: AsyncSession, pending_id: str) -> None:
    await _pending_store.delete(db, pending_id)


async def consume(db: AsyncSession, *, pending_id: str) -> PendingTelegramAction | None:
    """Atomically delete and return the pending action if it was active.

    Returns None if the row doesn't exist or has expired. Use this as the
    gate before dispatching: only one caller can succeed.
    """
    return await _pending_store.consume(db, pending_id=pending_id)
