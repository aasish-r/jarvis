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
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent clear won the race to create the fresh active Conversation;
        # the partial unique index rejected ours. Drop it and take the winner's.
        await db.rollback()
        fresh = await get_active(db, user_id)
        if fresh is None:
            raise
        return fresh

    logger.info("Conversation cleared user=%s new=%s", user_id, fresh.id)
    return fresh


async def seed_coaching_message(
    db: AsyncSession,
    user_id: str,
    *,
    content: str,
    seed_kind: str,
    seed_id: str,
) -> Message:
    """Append the coach's persisted question for a coaching bell item (#179).

    This is the same user-initiated pattern as the session-resolution seed: the
    bell only pulls, and opening an item starts a conversation the user chose to
    open. No LLM, no View Component, no notification. Re-seeding the same item
    (a double tap, a retry) returns the existing message rather than stacking a
    duplicate: the deterministic question is the idempotency key while it is the
    last thing in the thread.
    """
    text = content.strip()
    if not text:
        raise ValueError("A coaching seed needs the coach's question.")
    conversation = await get_or_create_active(db, user_id)
    messages = await list_messages(db, conversation.id)
    if messages and messages[-1].role == "assistant" and messages[-1].content == text:
        return messages[-1]
    message = await append_message(db, conversation.id, "assistant", text)
    logger.info(
        "Seeded coaching message user=%s kind=%s seed=%s message=%s",
        user_id,
        seed_kind,
        seed_id,
        message.id,
    )
    return message


async def find_seeded_coaching_message(
    db: AsyncSession,
    user_id: str,
    content: str,
) -> Message | None:
    """The coach's deterministic question already in the active conversation.

    ``seed_coaching_message`` only dedupes against the tail of the thread. A
    check-back that was opened and then followed by other turns needs a wider
    look: the raise is already open, so the same question anywhere in the
    current conversation is the idempotent answer and must not be appended
    again. A cleared conversation has no active row and returns ``None``, which
    is the cue to re-seed it once.
    """
    text = content.strip()
    if not text:
        return None
    conversation = await get_active(db, user_id)
    if conversation is None:
        return None
    for message in reversed(await list_messages(db, conversation.id)):
        if message.role == "assistant" and message.content == text:
            return message
    return None
