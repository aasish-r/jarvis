"""AsyncIOScheduler infrastructure for in-process cron jobs.

Per Phase 8 RESEARCH.md Pattern 4 + Pitfall 8: this module uses uvicorn's
running asyncio loop. **Never use ``BackgroundScheduler`` here** — it runs in a
separate thread and async DB calls would fail with "no running event loop."

Currently registers exactly one job — ``gcal_ping`` — that runs daily at
04:00 UTC (= 09:30 IST per the India-only deployment). Future cron jobs land
in this module and the per-job factory pattern.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _gcal_ping_job() -> None:
    """Daily token-health check entry point.

    Lazy-imports inside the function body to avoid circular imports at module
    load time (``app.core.scheduler`` is imported by ``app.main`` before the
    domain modules finish wiring). Swallows all exceptions and logs at
    ``logger.exception`` per Pitfall 10 — the scheduler must never crash if a
    single job invocation fails.
    """
    try:
        from app.core.db import async_session
        from app.domains.gcal.service import ping_all_connections

        async with async_session() as db:
            await ping_all_connections(db)
            await db.commit()
    except Exception:
        logger.exception("GCal ping job failed")


def register_jobs() -> None:
    """Idempotently register all in-process cron jobs.

    ``replace_existing=True`` allows safe re-invocation (e.g. test reload);
    ``max_instances=1`` + ``coalesce=True`` prevent overlap if a previous run
    overran (Pitfall 10).
    """
    scheduler.add_job(
        _gcal_ping_job,
        trigger=CronTrigger.from_crontab("0 4 * * *"),
        id="gcal_ping",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan entry point. Wired in main.py via ``FastAPI(lifespan=...)``."""
    register_jobs()
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
