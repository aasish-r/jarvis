"""One model-parameterized store for staged pending actions.

A destructive confirmation stages a row and then needs the same atomic consume
gate: answer the row and return it only if it is still open and unexpired, so
exactly one caller wins. ``PendingStore`` owns that lifecycle for whichever model
a domain passes in, so no caller restates create/get/get_active/delete/consume.

Consuming records the row's ``resolution`` (``approved`` / ``rejected``) instead
of deleting it (#549): whoever staged the row can later read how it ended.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete as sa_delete
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

DEFAULT_PENDING_TTL_SECONDS = 3600


class PendingStore:
    """Create/get/get_active/delete/consume over one pending-action model.

    The model must expose ``id``, ``expires_at`` and a nullable ``resolution``
    column; ``user_id`` is set on create. Any other model columns are passed to
    :meth:`create` as keyword fields, so each domain keeps its own row shape
    while sharing one gate.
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
        if row is None or row.resolution is not None:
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

    async def consume(self, db: AsyncSession, *, pending_id: str, resolution: str):
        """Atomically answer and return a row only if it is still open and unexpired.

        ``resolution`` is recorded on the row (``approved`` / ``rejected``); a
        second consume, or one after expiry, returns ``None``.
        """
        now = datetime.now(UTC)
        result = await db.execute(
            update(self.model)
            .where(
                self.model.id == pending_id,
                self.model.expires_at > now,
                self.model.resolution.is_(None),
            )
            .values(resolution=resolution)
            .returning(self.model)
            .execution_options(synchronize_session=False)
        )
        row = result.scalar_one_or_none()
        await db.flush()
        if row is not None:
            # The RETURNING row may be an identity-map object loaded before the
            # update; keep it in step without marking it dirty.
            set_committed_value(row, "resolution", resolution)
        return row
