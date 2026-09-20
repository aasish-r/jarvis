"""One model-parameterized store for staged pending actions.

Both the Conversation's destructive confirmations and the Telegram
pending-action flow stage a row and then need the same atomic consume gate:
delete the row and return it only if it is still unexpired, so exactly one
caller wins. ``PendingStore`` owns that lifecycle for whichever model a domain
passes in, so neither caller restates create/get/get_active/delete/consume.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_PENDING_TTL_SECONDS = 3600


class PendingStore:
    """Create/get/get_active/delete/consume over one pending-action model.

    The model must expose ``id`` and ``expires_at`` columns; ``user_id`` is set
    on create. Any other model columns are passed to :meth:`create` as keyword
    fields, so each domain keeps its own row shape while sharing one gate.
    """

    def __init__(self, model, *, ttl_seconds: int = DEFAULT_PENDING_TTL_SECONDS):
        self.model = model
        self.ttl_seconds = ttl_seconds

    def _expiry(self, ttl_seconds: int | None = None) -> datetime:
        seconds = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        return datetime.now(UTC) + timedelta(seconds=seconds)

    async def create(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        ttl_seconds: int | None = None,
        **fields,
    ):
        row = self.model(user_id=user_id, expires_at=self._expiry(ttl_seconds), **fields)
        db.add(row)
        await db.flush()
        return row

    async def get(self, db: AsyncSession, pending_id: str):
        result = await db.execute(select(self.model).where(self.model.id == pending_id))
        return result.scalar_one_or_none()

    async def get_active(self, db: AsyncSession, pending_id: str):
        row = await self.get(db, pending_id)
        if row is None:
            return None
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires <= datetime.now(UTC):
            return None
        return row

    async def delete(self, db: AsyncSession, pending_id: str) -> None:
        await db.execute(sa_delete(self.model).where(self.model.id == pending_id))
        await db.flush()

    async def consume(self, db: AsyncSession, *, pending_id: str):
        """Atomically delete and return a row only if it is still unexpired."""
        now = datetime.now(UTC)
        result = await db.execute(
            sa_delete(self.model)
            .where(self.model.id == pending_id, self.model.expires_at > now)
            .returning(self.model)
            .execution_options(synchronize_session=False)
        )
        row = result.scalar_one_or_none()
        await db.flush()
        return row
