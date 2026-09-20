"""Generic persistence for user-owned, date-stamped rows.

The log domains (sleep, events, mental, fitness, nutrition) share one shape:
rows are keyed by ``id``, scoped to a ``user_id``, and stamped with a ``date``.
Their services each re-implemented the same select/insert/update/delete and the
same "recent N days" window. :class:`OwnerScopedResource` captures that shape
once; the domain services stay thin and keep their domain-specific behavior
(calorie recompute, status filters, ordering) as small wrappers.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.effects import EffectResource, write_effect
from app.core.models import Base

logger = logging.getLogger(__name__)


class OwnerScopedResource[ModelT: Base]:
    """CRUD plus a windowed read for a user-owned, date-stamped model.

    An optional ``effect`` makes the resource declare the resource it dirtied on
    every write, so the effect travels with the data shape instead of being
    restated by each service and router that touches the row.
    """

    def __init__(
        self,
        model: type[ModelT],
        *,
        label: str,
        effect: EffectResource | None = None,
    ) -> None:
        self.model = model
        self.label = label
        self.effect = effect

    def _declare_effect(self) -> None:
        if self.effect is not None:
            write_effect(self.effect)

    async def get(self, db: AsyncSession, user_id: str, row_id: str) -> ModelT | None:
        """Return the row with ``row_id`` owned by ``user_id``, or ``None``."""
        result = await db.execute(
            select(self.model).where(
                self.model.id == row_id,
                self.model.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        db: AsyncSession,
        user_id: str,
        *,
        where: ColumnElement[bool] | None = None,
        order_by: Any = None,
    ) -> list[ModelT]:
        """List every row owned by ``user_id``, optionally filtered/ordered."""
        stmt = select(self.model).where(self.model.user_id == user_id)
        if where is not None:
            stmt = stmt.where(where)
        if order_by is not None:
            stmt = stmt.order_by(order_by)
        result = await db.execute(stmt)
        rows = list(result.scalars().all())
        logger.debug("Listed %s user=%s count=%d", self.label, user_id, len(rows))
        return rows

    def build(self, user_id: str, data: dict) -> ModelT:
        """Construct (but do not persist) a row from ``data``."""
        return self.model(user_id=user_id, **data)

    async def persist(self, db: AsyncSession, row: ModelT) -> ModelT:
        """Add, flush, and refresh a pre-built row."""
        db.add(row)
        await db.flush()
        await db.refresh(row)
        self._declare_effect()
        logger.info("%s created id=%s user=%s", self.label, row.id, row.user_id)
        return row

    async def create(self, db: AsyncSession, user_id: str, data: dict) -> ModelT:
        """Build a row from ``data`` and persist it."""
        return await self.persist(db, self.build(user_id, data))

    def apply(self, row: ModelT, data: dict) -> ModelT:
        """Set every key from ``data`` onto ``row`` without flushing."""
        for key, value in data.items():
            setattr(row, key, value)
        return row

    async def save_changes(self, db: AsyncSession, row: ModelT) -> ModelT:
        """Flush and refresh a mutated row."""
        await db.flush()
        await db.refresh(row)
        self._declare_effect()
        logger.info("%s updated id=%s user=%s", self.label, row.id, row.user_id)
        return row

    async def update(self, db: AsyncSession, row: ModelT, data: dict) -> ModelT:
        """Apply ``data`` onto ``row`` then flush and refresh."""
        self.apply(row, data)
        return await self.save_changes(db, row)

    async def delete(self, db: AsyncSession, row: ModelT) -> None:
        """Delete ``row`` and flush."""
        logger.info("%s deleted id=%s user=%s", self.label, row.id, row.user_id)
        await db.delete(row)
        await db.flush()
        self._declare_effect()

    async def recent(
        self,
        db: AsyncSession,
        user_id: str,
        days: int,
        *,
        today: date,
        where: ColumnElement[bool] | None = None,
        order_by: Any = None,
    ) -> list[ModelT]:
        """Rows within the last ``days`` (inclusive), newest first.

        ``today`` is passed in by the caller so each domain keeps its existing
        clock semantics (``date.today()`` vs a user-local date) unchanged.
        """
        cutoff = today - timedelta(days=days - 1)
        window = self.model.date >= cutoff
        if where is not None:
            window = window & where
        return await self.list(
            db,
            user_id,
            where=window,
            order_by=order_by if order_by is not None else self.model.date.desc(),
        )
