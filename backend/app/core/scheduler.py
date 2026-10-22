"""AsyncIOScheduler infrastructure for in-process cron jobs.

Per Phase 8 RESEARCH.md Pattern 4 + Pitfall 8: this module uses uvicorn's
running asyncio loop. **Never use ``BackgroundScheduler`` here** — it runs in a
separate thread and async DB calls would fail with "no running event loop."

Jobs are registered in :func:`register_jobs`; each one is a thin wrapper that
lazy-imports its domain service inside the function body (so module load order
cannot create a cycle) and swallows/logs its own exceptions (Pitfall 10).
``gcal_busy_sync`` refreshes the cached calendar busy rollup (#169).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def list_user_timezones() -> list[tuple[str, str, str]]:
    from sqlalchemy import select

    from app.core.db import async_session
    from app.core.models import User

    async with async_session() as db:
        rows = await db.execute(select(User.id, User.name, User.timezone))
        return list(rows.tuples())


async def generate_daily_for_user(user_id: str, local_date: date, user_name: str) -> None:
    """Generate the day's summary with the coach's digest attached (#185/#186).

    The orchestration lives in ``app.ai`` because the digest is a coaching read
    and the reflection is a persistence record: neither domain may import the
    other, and this seam composes them without a cycle.
    """
    from app.ai.coaching_digest import generate_daily_with_digest
    from app.core.db import async_session

    async with async_session() as db:
        await generate_daily_with_digest(db, user_id, local_date, user_name)
        await db.commit()


async def generate_weekly_for_user(user_id: str, week_start: date) -> None:
    from app.core.db import async_session
    from app.domains.notifications.service import create_weekly_ready
    from app.domains.weekly_summaries.service import generate_if_missing

    async with async_session() as db:
        summary, created = await generate_if_missing(db, user_id, week_start)
        if created:
            await create_weekly_ready(db, user_id, week_start, summary.id)
        await db.commit()


async def generate_monthly_for_user(user_id: str, month_start: date, user_name: str) -> None:
    from app.core.db import async_session
    from app.domains.monthly_reflections.service import generate_if_missing

    async with async_session() as db:
        await generate_if_missing(db, user_id, month_start, user_name)
        await db.commit()


async def extract_journal_for_user(user_id: str, entry_date: date) -> None:
    from app.core.db import async_session
    from app.domains.journal.service import get_entry, trigger_extraction

    async with async_session() as db:
        entry = await get_entry(db, user_id, entry_date)
        if (
            not entry
            or not entry.content.strip()
            or entry.extraction_status not in {"pending", "stale"}
        ):
            return
        await trigger_extraction(db, user_id, entry)
        await db.commit()


async def mine_journal_for_user(user_id: str) -> None:
    """Mine one user's journal intentions after the local extraction pass (#181)."""
    from app.core.db import async_session
    from app.domains.suggestions.journal_mining import mine_user_pending_journals

    async with async_session() as db:
        await mine_user_pending_journals(db, user_id)
        await db.commit()


async def create_next_day_reminder_for_user(user_id: str, target_date: date) -> None:
    from app.core.db import async_session
    from app.domains.notifications.service import create_next_day_plan_ready

    async with async_session() as db:
        await create_next_day_plan_ready(db, user_id, target_date)
        await db.commit()


async def _scheduled_reflections_job(now: datetime | None = None) -> None:
    instant = now or datetime.now(UTC)
    for user_id, user_name, timezone_name in await list_user_timezones():
        try:
            local_now = instant.astimezone(ZoneInfo(timezone_name))
            if local_now.hour == 23 and local_now.minute == 0:
                await extract_journal_for_user(user_id, local_now.date())
                # Mining runs after extraction and per user-local day, so a
                # server-time cron never decides which journal day is due (#181).
                # It is isolated: a mining failure must not cost the user their
                # next-day reminder.
                try:
                    await mine_journal_for_user(user_id)
                except Exception:
                    logger.exception("Journal mining step failed user=%s", user_id)
                await create_next_day_reminder_for_user(
                    user_id, local_now.date() + timedelta(days=1)
                )
            if local_now.hour != 22 or local_now.minute != 0:
                continue
            await generate_daily_for_user(user_id, local_now.date(), user_name)
            if local_now.weekday() == 6:
                await generate_weekly_for_user(user_id, local_now.date() - timedelta(days=6))
            if local_now.day == 1:
                previous_month_start = (
                    local_now.date().replace(day=1) - timedelta(days=1)
                ).replace(day=1)
                await generate_monthly_for_user(user_id, previous_month_start, user_name)
        except Exception:
            logger.exception("Scheduled reflections failed user=%s", user_id)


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


async def _gcal_busy_sync_job() -> None:
    """Refresh the cached calendar busy rollup for every active connection.

    Runs more often than the daily ping because a day's cached busy/free state
    is what the coach reads instead of a live Google call (#169); a stale cache
    reads as ``stale`` rather than ``ok``, so a missed run degrades honestly.
    """
    try:
        from app.core.db import async_session
        from app.domains.gcal.service import sync_all_connections

        async with async_session() as db:
            await sync_all_connections(db)
            await db.commit()
    except Exception:
        logger.exception("GCal busy sync job failed")


async def _coaching_check_backs_job() -> None:
    """Hourly: stage each user's one overdue-task check for their local day (#183).

    A check-back is the coach's question about a task whose due date has passed,
    never a push. The staging function commits per user, so one bad row cannot
    roll back the rest of the run.
    """
    try:
        from app.core.db import async_session
        from app.domains.suggestions.check_backs import (
            stage_due_check_backs_for_all_users,
        )

        async with async_session() as db:
            await stage_due_check_backs_for_all_users(db)
    except Exception:
        logger.exception("Coaching check-back staging job failed")


async def _auto_miss_sweep_job() -> None:
    """Hourly auto-miss sweep."""
    try:
        from app.core.db import async_session
        from app.domains.planner.service import sweep_auto_missed

        async with async_session() as db:
            await sweep_auto_missed(db)
            await db.commit()
    except Exception:
        logger.exception("Auto-miss sweep job failed")


async def _dispatch_notifications_job() -> None:
    try:
        from app.core.db import async_session
        from app.domains.notifications.dispatch import dispatch_due

        async with async_session() as db:
            await dispatch_due(db)
            await db.commit()
    except Exception:
        logger.exception("Notifications dispatch job failed")


async def _purge_deleted_tasks_job() -> None:
    """Daily hard-delete of tasks soft-deleted more than 30 days ago (ADR-0023)."""
    try:
        from app.core.db import async_session
        from app.domains.tasks.service import purge_deleted_tasks

        async with async_session() as db:
            await purge_deleted_tasks(db)
            await db.commit()
    except Exception:
        logger.exception("Soft-deleted task purge job failed")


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
    scheduler.add_job(
        _gcal_busy_sync_job,
        trigger=CronTrigger.from_crontab("10 */6 * * *"),
        id="gcal_busy_sync",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _auto_miss_sweep_job,
        trigger=CronTrigger.from_crontab("5 * * * *"),
        id="auto_miss_sweep",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _coaching_check_backs_job,
        trigger=CronTrigger.from_crontab("10 * * * *"),
        id="coaching_check_backs",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _dispatch_notifications_job,
        trigger=CronTrigger.from_crontab("* * * * *"),
        id="notifications_dispatch",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _scheduled_reflections_job,
        trigger=CronTrigger.from_crontab("* * * * *"),
        id="scheduled_reflections",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _purge_deleted_tasks_job,
        trigger=CronTrigger.from_crontab("15 4 * * *"),
        id="purge_deleted_tasks",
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
