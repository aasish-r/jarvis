import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.conversation.models import Conversation, Message

logger = logging.getLogger(__name__)


async def get_active(db: AsyncSession, user_id: str) -> Conversation | None:
    """Return the user's active Conversation without creating one, if any."""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == user_id, Conversation.status == "active")
        .order_by(Conversation.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_or_create_active(db: AsyncSession, user_id: str) -> Conversation:
    conversation = await get_active(db, user_id)
    if conversation is not None:
        return conversation

    conversation = Conversation(user_id=user_id, status="active")
    db.add(conversation)
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent turn won the race to create the active Conversation; the
        # partial unique index rejected ours. Drop it and take the existing one.
        await db.rollback()
        conversation = await get_active(db, user_id)
        if conversation is None:
            raise
        return conversation

    logger.info("Conversation created user=%s id=%s", user_id, conversation.id)
    return conversation


async def list_messages(db: AsyncSession, conversation_id: str) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return list(result.scalars().all())


async def append_message(
    db: AsyncSession,
    conversation_id: str,
    role: str,
    content: str,
    view_references: list[dict] | None = None,
    attachments: list[dict] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        view_references=view_references or [],
        attachments=attachments or [],
    )
    db.add(message)
    await db.flush()
    return message


async def clear_conversation(db: AsyncSession, user_id: str) -> Conversation:
    """Archive every active Conversation for the user and start a fresh one."""
    result = await db.execute(
        select(Conversation).where(Conversation.user_id == user_id, Conversation.status == "active")
    )
    for conversation in result.scalars().all():
        conversation.status = "archived"
    await db.flush()

    fresh = Conversation(user_id=user_id, status="active")
    db.add(fresh)
    await db.flush()
    logger.info("Conversation cleared user=%s new=%s", user_id, fresh.id)
    return fresh
