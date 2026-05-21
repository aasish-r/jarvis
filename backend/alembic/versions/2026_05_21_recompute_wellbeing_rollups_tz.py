"""recompute wellbeing rollups under each user's tz — Phase 5 timezone foundation (D-11)

Revision ID: rcmp_rollups_2605
Revises: tz_users_2605
Create Date: 2026-05-21

Data-only migration. After Plan 02 made ``_day_bounds`` tz-aware, every existing
``wellbeing_daily_rollups`` row was bucketed under UTC midnight rather than the
user's local-tz midnight. This migration walks every user, computes the set of
local dates that have any ``wellbeing_events`` row (mapping
``occurred_at -> ZoneInfo(user.timezone).date()``), and calls the (now tz-aware)
idempotent ``recompute_rollups_for_dates`` for each user across that local-date
set.

D-11 chose the recompute path over a manual SQL UPDATE because rollups are
fully derived from raw events; the idempotency guarantee makes this strictly
safe (re-running the migration is a no-op if rollups are already correct).

SQLite has no native tz support, so the per-user date set is computed in
Python: SELECT (id, occurred_at) per user, ``occurred_at.astimezone(tz).date()``
in a loop, dedupe.

Downgrade is intentionally a no-op (rollups are re-derivable from raw events,
which are immutable; there is no inverse "un-bucket" operation).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "rcmp_rollups_2605"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "tz_users_2605"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _to_async_url(sync_url: str) -> str:
    """Convert a sync sqlite URL to its aiosqlite equivalent.

    Alembic configures ``sqlalchemy.url = sqlite:///../data/jarvis.db`` (sync).
    The recompute helper is async and needs ``sqlite+aiosqlite:///...``.
    """
    if sync_url.startswith("sqlite:///"):
        return sync_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if sync_url.startswith("sqlite://"):
        return sync_url.replace("sqlite://", "sqlite+aiosqlite://", 1)
    return sync_url  # pragma: no cover — non-sqlite envs not used in v2.0a


async def _run_async_upgrade(async_url: str) -> None:
    # Late imports: SQLAlchemy models and the recompute function pull in app
    # imports that are already loaded by env.py — keep them inside the async
    # function so a `pip install`-only environment without app imports doesn't
    # eagerly fail at import time.
    from app.core.models import User
    from app.domains.wellbeing.models import WellbeingEvent
    from app.domains.wellbeing.rollups import recompute_rollups_for_dates

    engine = create_async_engine(async_url, future=True)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_maker() as session:
            users = (await session.execute(select(User.id, User.timezone))).all()
            for user_id, tz_name in users:
                tz = ZoneInfo(tz_name)
                ev_rows = (
                    await session.execute(
                        select(WellbeingEvent.occurred_at).where(WellbeingEvent.user_id == user_id)
                    )
                ).all()
                if not ev_rows:
                    continue
                # Compute the per-user set of LOCAL dates that have events.
                local_dates: set = set()
                for (occurred_at,) in ev_rows:
                    if occurred_at.tzinfo is None:
                        occurred_at = occurred_at.replace(tzinfo=UTC)
                    local_dates.add(occurred_at.astimezone(tz).date())
                if not local_dates:
                    continue
                # Idempotent: deletes existing rollups for these (user, dates)
                # then rebuilds from raw events under the user's tz.
                await recompute_rollups_for_dates(session, user_id, sorted(local_dates))
            await session.commit()
    finally:
        await engine.dispose()


def upgrade() -> None:
    bind = op.get_bind()
    sync_url = str(bind.engine.url)
    async_url = _to_async_url(sync_url)
    asyncio.run(_run_async_upgrade(async_url))


def downgrade() -> None:
    # Data-only migration: rollups are idempotent and re-derivable from raw
    # events; downgrade has no inverse.
    pass
