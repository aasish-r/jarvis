"""Persistence for Assistant actions (confirmations and undo records).

The create/get/get_active/delete/consume shape generalizes the Telegram
pending-action service: callers stage a row, then `consume_pending` is the
atomic gate that lets exactly one caller execute it.
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pending import consume_pending_row
from app.domains.assistant_actions.models import AssistantAction, PendingAction

logger = logging.getLogger(__name__)

PENDING_ACTION_TTL_SECONDS = 3600


async def create_pending(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability_name: str,
    params: dict,
    summary: str,
    ttl_seconds: int = PENDING_ACTION_TTL_SECONDS,
) -> PendingAction:
    pending = PendingAction(
        user_id=user_id,
        conversation_id=conversation_id,
        capability_name=capability_name,
        params=params,
        summary=summary,
        expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
    )
    db.add(pending)
    await db.flush()
    logger.info("Pending action staged user=%s capability=%s", user_id, capability_name)
    return pending


async def get_pending(db: AsyncSession, pending_id: str) -> PendingAction | None:
    result = await db.execute(select(PendingAction).where(PendingAction.id == pending_id))
    return result.scalar_one_or_none()


async def get_active_pending(db: AsyncSession, pending_id: str) -> PendingAction | None:
    pending = await get_pending(db, pending_id)
    if pending is None:
        return None
    expires = pending.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        return None
    return pending


async def delete_pending(db: AsyncSession, pending_id: str) -> None:
    await db.execute(sa_delete(PendingAction).where(PendingAction.id == pending_id))
    await db.flush()


async def consume_pending(db: AsyncSession, *, pending_id: str) -> PendingAction | None:
    """Atomically delete and return the pending action if it was active.

    Returns None if the row doesn't exist or has expired. Only one caller wins.
    """
    return await consume_pending_row(db, PendingAction, pending_id)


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
