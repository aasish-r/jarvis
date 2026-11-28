"""Persistence for Assistant actions (confirmations and undo records).

The create/get/get_active/delete/consume shape generalizes the Telegram
pending-action service: callers stage a row, then `consume_pending` is the
atomic gate that lets exactly one caller execute it.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pending import PendingStore
from app.domains.assistant_actions.models import AssistantAction, PendingAction

logger = logging.getLogger(__name__)

PENDING_ACTION_TTL_SECONDS = 3600

PENDING_APPROVED = "approved"
PENDING_REJECTED = "rejected"
PENDING_RESOLUTIONS = (PENDING_APPROVED, PENDING_REJECTED)

# The Conversation's staged destructive Capabilities all share this store.
_pending_store = PendingStore(PendingAction, ttl_seconds=PENDING_ACTION_TTL_SECONDS)


async def create_pending(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability_name: str,
    params: dict,
    summary: str,
    items: list[dict] | None = None,
    ttl_seconds: int = PENDING_ACTION_TTL_SECONDS,
) -> PendingAction:
    pending = await _pending_store.create(
        db,
        user_id=user_id,
        ttl_seconds=ttl_seconds,
        conversation_id=conversation_id,
        capability_name=capability_name,
        params=params,
        summary=summary,
        items=items or [],
    )
    logger.info("Pending action staged user=%s capability=%s", user_id, capability_name)
    return pending


async def get_pending(db: AsyncSession, pending_id: str) -> PendingAction | None:
    return await _pending_store.get(db, pending_id)


async def get_active_pending(db: AsyncSession, pending_id: str) -> PendingAction | None:
    return await _pending_store.get_active(db, pending_id)


async def delete_pending(db: AsyncSession, pending_id: str) -> None:
    await _pending_store.delete(db, pending_id)


async def consume_pending(
    db: AsyncSession, *, pending_id: str, resolution: str
) -> PendingAction | None:
    """Atomically answer (``approved`` / ``rejected``) and return an active pending action.

    Returns None if the row doesn't exist, has expired or was already answered.
    Only one caller wins. The row is kept with its ``resolution`` so whoever
    staged it can read how it ended (a journal note, #549).
    """
    if resolution not in PENDING_RESOLUTIONS:
        raise ValueError(f"Unknown pending resolution: {resolution!r}")
    return await _pending_store.consume(db, pending_id=pending_id, resolution=resolution)


async def record_action(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability_name: str,
    params: dict,
    undo_capability_name: str | None = None,
    undo_params: dict | None = None,
) -> AssistantAction:
    action = AssistantAction(
        user_id=user_id,
        conversation_id=conversation_id,
        capability_name=capability_name,
        params=params,
        undo_capability_name=undo_capability_name,
        undo_params=undo_params,
        status="applied",
    )
    db.add(action)
    await db.flush()
    return action


async def get_action(db: AsyncSession, action_id: str) -> AssistantAction | None:
    result = await db.execute(select(AssistantAction).where(AssistantAction.id == action_id))
    return result.scalar_one_or_none()


async def list_actions_for_messages(
    db: AsyncSession, message_ids: list[str]
) -> dict[str, list[AssistantAction]]:
    if not message_ids:
        return {}
    result = await db.execute(
        select(AssistantAction)
        .where(AssistantAction.message_id.in_(message_ids))
        .order_by(AssistantAction.created_at)
    )
    by_message: dict[str, list[AssistantAction]] = {}
    for action in result.scalars().all():
        by_message.setdefault(action.message_id, []).append(action)
    return by_message


async def mark_undone(db: AsyncSession, action: AssistantAction) -> AssistantAction:
    action.status = "undone"
    await db.flush()
    await db.refresh(action)
    return action
