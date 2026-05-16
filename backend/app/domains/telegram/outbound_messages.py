import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram.outbound_models import TaskOutboundMessage

logger = logging.getLogger(__name__)


async def record(
    db: AsyncSession, *, user_id: str, chat_id: str, message_id: int, task_id: str
) -> TaskOutboundMessage:
    """Idempotently record (chat_id, message_id) -> task_id mapping.

    Safe against webhook retries: if a row with the same
    (chat_id, message_id, task_id) already exists, that row is returned
    unchanged. Relies on the unique constraint on (chat_id, message_id).
    """
    existing = await db.execute(
        select(TaskOutboundMessage).where(
            TaskOutboundMessage.chat_id == chat_id,
            TaskOutboundMessage.message_id == message_id,
        )
    )
    row = existing.scalar_one_or_none()
    if row is not None:
        if row.task_id == task_id and row.user_id == user_id:
            return row
        logger.warning(
            "Outbound message already mapped to a different task chat=%s msg=%d "
            "existing_task=%s new_task=%s",
            chat_id,
            message_id,
            row.task_id,
            task_id,
        )
        return row

    row = TaskOutboundMessage(
        user_id=user_id, chat_id=chat_id, message_id=message_id, task_id=task_id
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        # Concurrent insert — fall back to the existing row.
        await db.rollback()
        result = await db.execute(
            select(TaskOutboundMessage).where(
                TaskOutboundMessage.chat_id == chat_id,
                TaskOutboundMessage.message_id == message_id,
            )
        )
        existing_row = result.scalar_one_or_none()
        if existing_row is None:
            raise
        return existing_row
    logger.debug("Recorded task outbound chat=%s msg=%d task=%s", chat_id, message_id, task_id)
    return row


async def lookup(db: AsyncSession, *, chat_id: str, message_id: int) -> TaskOutboundMessage | None:
    result = await db.execute(
        select(TaskOutboundMessage).where(
            TaskOutboundMessage.chat_id == chat_id,
            TaskOutboundMessage.message_id == message_id,
        )
    )
    return result.scalar_one_or_none()
