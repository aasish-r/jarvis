"""Core-owned FK-ordered retention deletes (ADR-0025).

A domain owns its tables and may not write across a domain boundary. Retention
purging is the exception that proves the rule: permanently removing a row that
other domains reference means deleting those dependent rows first, and the only
complete view of who references what lives in ``Base.metadata``. Rather than let
each domain introspect (and delete from) its neighbours' tables, the FK-ordered
delete lives here in core, which is explicitly allowed to touch the global
metadata. A domain service declares *what* to purge and core performs the
ordered deletes.
"""

import logging

from sqlalchemy import delete as sa_delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.schema import Table

logger = logging.getLogger(__name__)


async def delete_with_dependents(db: AsyncSession, *, table: Table, ids: list[str]) -> int:
    """Hard-delete ``ids`` from ``table`` after deleting every row that FKs it.

    Discovers the dependent tables from ``Base.metadata`` (a table edge is an FK
    whose column is this table's ``id``) and issues a delete per table before the
    owning row, so no foreign key is ever violated. Returns the number of ids
    requested for deletion.
    """
    from app.core.models import Base

    if not ids:
        return 0

    for other in Base.metadata.tables.values():
        if other is table:
            continue
        for fk in other.foreign_keys:
            if fk.column.table is table and fk.column.name == "id":
                await db.execute(sa_delete(other).where(fk.parent.in_(ids)))

    await db.execute(sa_delete(table).where(table.c.id.in_(ids)))
    logger.info("Purged rows table=%s count=%d", table.name, len(ids))
    return len(ids)
