"""Shared pending-action primitives.

Both the Telegram pending-action flow and the Assistant's destructive
confirmations stage a row and then need the same atomic consume gate: delete the
row and return it only if it is still unexpired, so exactly one caller wins.
"""

from datetime import UTC, datetime

from sqlalchemy import delete as sa_delete
from sqlalchemy.ext.asyncio import AsyncSession


async def consume_pending_row(db: AsyncSession, model, pending_id: str):
    """Atomically delete and return a pending row if it is still unexpired.

    Returns None if the row doesn't exist or has expired. The caller supplies the
    mapped class; it must expose ``id`` and ``expires_at`` columns.
    """
    now = datetime.now(UTC)
    result = await db.execute(
        sa_delete(model)
        .where(model.id == pending_id, model.expires_at > now)
        .returning(model)
        .execution_options(synchronize_session=False)
    )
    row = result.scalar_one_or_none()
    await db.flush()
    return row
