import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram.outbound_models import TaskOutboundMessage

logger = logging.getLogger(__name__)


async def record(
    db: AsyncSession, *, user_id: str, chat_id: str, message_id: int, task_id: str
) -> TaskOutboundMessage:
    row = TaskOutboundMessage(
        user_id=user_id, chat_id=chat_id, message_id=message_id, task_id=task_id
    )
    db.add(row)
    await db.flush()
    logger.debug(
        "Recorded task outbound chat=%s msg=%d task=%s", chat_id, message_id, task_id
    )
    return row


async def lookup(
    db: AsyncSession, *, chat_id: str, message_id: int
) -> TaskOutboundMessage | None:
    result = await db.execute(
        select(TaskOutboundMessage).where(
            TaskOutboundMessage.chat_id == chat_id,
            TaskOutboundMessage.message_id == message_id,
        )
    )
    return result.scalar_one_or_none()
