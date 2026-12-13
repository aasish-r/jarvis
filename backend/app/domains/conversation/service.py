import logging
from collections.abc import Callable, Sequence
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.conversation.models import (
    CONVERSATION_STATUS_JOURNAL,
    ROLE_OWNER_ACT,
    Conversation,
    Message,
)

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


async def get_or_create_journal_thread(db: AsyncSession, user_id: str, day: date) -> Conversation:
    """The day's hidden journal thread, created on first use (ADR-0059 §1).

    Every journal-originated write runs in, and is recorded under, this thread:
    a read, a tapped margin choice, and an approve, reject or undo from the
    margin. It is never ``active``, so it can never become the user's
    Conversation. A concurrent create loses to ``uq_conversations_journal_day``
    inside a savepoint, so the caller's transaction survives.
    """
    query = select(Conversation).where(
        Conversation.user_id == user_id, Conversation.journal_day == day
    )
    existing = (await db.execute(query)).scalar_one_or_none()
    if existing is not None:
        return existing
    thread = Conversation(user_id=user_id, status=CONVERSATION_STATUS_JOURNAL, journal_day=day)
    try:
        async with db.begin_nested():
            db.add(thread)
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(query)).scalar_one_or_none()
        if existing is None:
            raise
        return existing
    return thread


async def list_messages(db: AsyncSession, conversation_id: str) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return list(result.scalars().all())


def latest_view_bearing_message(messages: Sequence[Message]) -> Message | None:
    """The newest assistant message that rendered views: the Panel-Set decider.

    The Side Panel is rebuilt from the most recent assistant message carrying
    View References (``useConversation.persistedPanelSet`` on the web): a
    text-only turn leaves the current set in place, while a later view-bearing
    turn replaces it. This message — not the newest reference of a component
    anywhere in the thread — is the one definition of "what is on screen".
    """
    for message in reversed(messages):
        if message.role != "assistant":
            continue
        if message.view_references:
            return message
    return None


def active_view_references(messages: Sequence[Message]) -> list[dict]:
    """The View References the Side Panel currently shows (the Panel-Set rule)."""
    message = latest_view_bearing_message(messages)
    if message is None:
        return []
    return [
        reference for reference in (message.view_references or []) if isinstance(reference, dict)
    ]


async def find_active_view_reference(
    db: AsyncSession,
    user_id: str,
    *,
    component_id: str,
    match: Callable[[dict], bool] | None = None,
) -> tuple[Message, dict] | None:
    """The active Panel Set's reference for one component, with its message.

    ``None`` means the newest view-bearing assistant message does not show that
    component (for example the user has since asked to see their tasks), so the
    Pane is closed and a stale seed message must not be treated as on screen.
    ``match`` filters on the reference's params (used to identify one suggestion).
    """
    conversation = await get_active(db, user_id)
    if conversation is None:
        return None
    message = latest_view_bearing_message(await list_messages(db, conversation.id))
    if message is None:
        return None
    for reference in reversed(message.view_references or []):
        if not isinstance(reference, dict):
            continue
        if reference.get("component_id") != component_id:
            continue
        if match is None or match(reference.get("params") or {}):
            return message, reference
    return None


async def append_message(
    db: AsyncSession,
    conversation_id: str,
    role: str,
    content: str,
    view_references: list[dict] | None = None,
    attachments: list[dict] | None = None,
    capability_calls: list[str] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        view_references=view_references or [],
        attachments=attachments or [],
        capability_calls=capability_calls or None,
    )
    db.add(message)
    await db.flush()
    return message


OWNER_ACT_PREFIX = "[In the app] "


async def append_owner_act(db: AsyncSession, conversation_id: str, act: str) -> Message:
    """Record a tap the owner made in the app, before the line reporting it (#577).

    ``act`` is first person ("I approved this on the card: Delete 'X'."). The
    message is hidden from the thread and replayed to the model as a user line.
    """
    return await append_message(db, conversation_id, ROLE_OWNER_ACT, f"{OWNER_ACT_PREFIX}{act}")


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
