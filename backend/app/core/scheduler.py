"""AsyncIOScheduler infrastructure for in-process cron jobs.

Per Phase 8 RESEARCH.md Pattern 4 + Pitfall 8: this module uses uvicorn's
running asyncio loop. **Never use ``BackgroundScheduler`` here** — it runs in a
separate thread and async DB calls would fail with "no running event loop."

Jobs are registered in :func:`register_jobs`; each one is a thin wrapper that
lazy-imports its domain service inside the function body (so module load order
cannot create a cycle) and swallows/logs its own exceptions (Pitfall 10).
``gcal_busy_sync`` refreshes the cached calendar busy rollup (#169).
``focus_pause_themes`` folds near-duplicate focus pause theme labels (#557). Journal
reads are not in ``register_jobs``: every journal write debounces its own
one-shot run through :func:`schedule_journal_extraction` (#214), and the run is
the Assistant reading the entry's new lines (#549, ADR-0059).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

# A journal write debounces its extraction run by this long: the run fires once,
# after the last write of a writing session (see ``schedule_journal_extraction``).
JOURNAL_EXTRACT_DEBOUNCE_SECONDS = 90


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


async def _extract_entry_and_commit(db, user_id: str, entry) -> None:
    """Have the Assistant read one entry and commit the status it leaves behind.

    ``trigger_extraction`` marks the entry ``failed`` before re-raising, and the
    scheduler session would roll that marker back on teardown — leaving the
    nightly sweep nothing to retry. Committing on the failure path keeps the
    marker durable; the error is still re-raised so the caller logs it. The read
    itself ran in a savepoint that was rolled back, so this commit holds only
    the marker, never a write the failed read applied before it raised.
    """
    from app.domains.journal.service import trigger_extraction

    try:
        await trigger_extraction(db, user_id, entry)
    except Exception:
        await db.commit()
        raise
    await db.commit()


async def extract_journal_for_user(user_id: str, entry_date: date) -> None:
    """Nightly read sweep for one user's entry, restricted to the given local date.

    ``failed`` is retried here: a run that aborts keeps its pre-run snapshot, so
    the delta it targets is the same one that failed. ``extracting`` is skipped —
    an in-flight run owns that entry and its own post-run check.
    """
    from app.core.db import async_session
    from app.domains.journal.service import extraction_lock, get_entry

    async with extraction_lock(user_id, entry_date), async_session() as db:
        entry = await get_entry(db, user_id, entry_date)
        if (
            not entry
            or not entry.content.strip()
            or entry.extraction_status == "extracting"
            or entry.extraction_status not in {"pending", "stale", "failed"}
        ):
            return
        await _extract_entry_and_commit(db, user_id, entry)


def schedule_journal_extraction(
    user_id: str, entry_date: date, delay_seconds: int = JOURNAL_EXTRACT_DEBOUNCE_SECONDS
) -> None:
    """Schedule (or reschedule) the one-shot delayed journal read for one entry.

    Called from the journal service on every content-changing write; a later
    write replaces the pending job (same id), so the run fires once, after the
    last write, per writing session. Never raises: a scheduling failure must not
    fail the save (the nightly sweep is the backstop).
    """
    try:
        scheduler.add_job(
            _run_journal_extraction_job,
            trigger=DateTrigger(run_date=datetime.now(UTC) + timedelta(seconds=delay_seconds)),
            id=f"journal_extract:{user_id}:{entry_date.isoformat()}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            kwargs={"user_id": user_id, "entry_date": entry_date},
        )
    except Exception:
        logger.exception(
            "Failed to schedule journal extraction user=%s date=%s", user_id, entry_date
        )


async def _run_journal_extraction_job(user_id: str, entry_date: date) -> None:
    """The debounced run: read whatever this entry has that the snapshot lacks.

    The entry is re-read under the per-entry extraction lock, so a run that
    started while another was in flight, or after the nightly sweep already
    extracted the text, does nothing. The post-run re-check is read *after* the
    commit: a write that landed mid-run leaves content ahead of the snapshot and
    schedules one more run after the debounce instead of being lost.
    """
    try:
        from app.core.db import async_session
        from app.domains.journal.service import extraction_lock, get_entry

        async with extraction_lock(user_id, entry_date), async_session() as db:
            entry = await get_entry(db, user_id, entry_date)
            if entry is None or not entry.content.strip():
                return
            if entry.extraction_status == "extracting":
                # Another run is in flight; its post-run check will pick up anything new.
                return
            if entry.extraction_status == "extracted" and entry.content == entry.extracted_content:
                return  # nothing new since the last run
            await _extract_entry_and_commit(db, user_id, entry)
            await db.refresh(entry)
            if entry.content != entry.extracted_content:
                # A write landed mid-run; extract the delta after the debounce.
                schedule_journal_extraction(user_id, entry_date)
    except Exception:
        logger.exception("Journal extraction job failed user=%s date=%s", user_id, entry_date)


async def extract_journal_backlog(user_id: str) -> None:
    """Read one user's unread journal entries after the local pass.

    The durable backstop for entries whose write-time/nightly extraction never
    completed (feature shipped later, crash, deploy mid-run). Runs after today's
    extraction so the newest entry is never queued behind the history.
    """
    from app.core.db import async_session
    from app.domains.journal.service import extract_journal_backlog_for_user

    async with async_session() as db:
        await extract_journal_backlog_for_user(db, user_id)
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
                # The backlog pass runs after the live one, per user-local day,
                # so a server-time cron never decides which journal day is due.
                # It is isolated: a backlog failure must not cost the user their
                # next-day reminder.
                try:
                    await extract_journal_backlog(user_id)
                except Exception:
                    logger.exception("Journal extraction backlog step failed user=%s", user_id)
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


async def _finance_gmail_sync_job() -> None:
    """Bounded Gmail evidence pass for every active finance connection (#353).

    Lazy-imports the capture service so scheduler module load stays acyclic and
    swallows/logs failures per Pitfall 10 (a bad pass must never stop the app).
    Each user's pass commits on its own and is capped per run.
    """
    try:
        from app.domains.finance.capture.gmail_service import sync_all_connections

        await sync_all_connections()
    except Exception:
        logger.exception("Finance Gmail sync job failed")


async def _finance_email_extract_job() -> None:
    """Bounded email-extraction pass over pending Gmail evidence (#354).

    The backstop for the pass that runs right after each Gmail sync: one owner
    per session and commit, capped per run, the model never called inside a
    write transaction. Failures are logged and swallowed (Pitfall 10).
    """
    try:
        from app.domains.finance.capture.processor import process_all_pending

        await process_all_pending()
    except Exception:
        logger.exception("Finance email extraction job failed")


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


async def materialize_recurring_for_user(user_id: str, local_day: date) -> None:
    """Materialize one user's occurrences and apply the Missed rule (#247).

    Runs both task-domain passes for one user in one session, then commits per
    user, so a bad row in one user's run cannot roll back the rest of the run.
    This is a write: both passes are asked to declare the ``tasks`` effect (the
    read paths call the same idempotent functions with no effect token).
    """
    from app.core.db import async_session
    from app.domains.tasks.auto_skip import auto_skip_missed_occurrences
    from app.domains.tasks.materialization import materialize_occurrences

    async with async_session() as db:
        await materialize_occurrences(db, user_id, through=local_day, emit_effect=True)
        await auto_skip_missed_occurrences(db, user_id, emit_effect=True)
        await db.commit()


async def _recurring_occurrences_job(now: datetime | None = None) -> None:
    """Hourly: give every user their local day's occurrences and mark misses (#247).

    Users' local midnights differ, so the job is hourly and resolves each user's
    local day from the run instant; a missed run self-heals on the next one.
    Per-user failures are logged and swallowed (scheduler convention): one user's
    bad data must not cost every other user their day.
    """
    instant = now or datetime.now(UTC)
    for user_id, _user_name, timezone_name in await list_user_timezones():
        try:
            local_day = instant.astimezone(ZoneInfo(timezone_name)).date()
            await materialize_recurring_for_user(user_id, local_day)
        except Exception:
            logger.exception("Recurring occurrences job failed user=%s", user_id)


async def raise_renewal_prompts_for_user(user_id: str, local_day: date) -> None:
    """Raise one user's due renewal prompts (#521) in their own session, then commit."""
    from app.core.db import async_session
    from app.domains.finance.renewal import raise_due_renewals

    async with async_session() as db:
        await raise_due_renewals(db, user_id, today=local_day)
        await db.commit()


async def _finance_renewals_job(now: datetime | None = None) -> None:
    """Hourly: raise "Worth renewing?" prompts in each user's local morning (#521).

    The window is the owner's local ``LOCAL_HOUR`` (their timezone, not the
    server's); the raise itself is idempotent per (Bill, cycle), so a repeated or
    missed run is harmless. Per-user failures are logged and swallowed.
    """
    from app.domains.finance.renewal import LOCAL_HOUR

    instant = now or datetime.now(UTC)
    for user_id, _user_name, timezone_name in await list_user_timezones():
        try:
            local_now = instant.astimezone(ZoneInfo(timezone_name))
            if local_now.hour != LOCAL_HOUR:
                continue
            await raise_renewal_prompts_for_user(user_id, local_now.date())
        except Exception:
            logger.exception("Finance renewal prompts failed user=%s", user_id)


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


async def _purge_ai_llm_calls_job() -> None:
    """Daily retention delete of LLM call telemetry older than 90 days (#304)."""
    try:
        from app.ai.telemetry import purge_old_llm_calls
        from app.core.db import async_session

        async with async_session() as db:
            await purge_old_llm_calls(db)
            await db.commit()
    except Exception:
        logger.exception("AI LLM call telemetry purge job failed")


async def _focus_pause_themes_job(now: datetime | None = None) -> None:
    """Daily: fold near-duplicate focus pause theme labels, keeping the owner's words (#557).

    One session and commit per owner, so one owner's failure (logged, swallowed)
    cannot roll back another's relabelling.
    """
    from app.core.db import async_session
    from app.domains.mental.pause_themes import consolidate_user_themes, users_with_themes

    instant = now or datetime.now(UTC)
    try:
        async with async_session() as db:
            user_ids = await users_with_themes(db, now=instant)
    except Exception:
        logger.exception("Focus pause themes job could not list owners")
        return
    for user_id in user_ids:
        try:
            async with async_session() as db:
                await consolidate_user_themes(db, user_id, now=instant)
                await db.commit()
        except Exception:
            logger.exception("Focus pause themes job failed user=%s", user_id)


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
        _finance_gmail_sync_job,
        trigger=CronTrigger.from_crontab("*/10 * * * *"),
        id="finance_gmail_sync",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _finance_email_extract_job,
        trigger=CronTrigger.from_crontab("*/5 * * * *"),
        id="finance_email_extract",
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
        _coaching_check_backs_job,
        trigger=CronTrigger.from_crontab("10 * * * *"),
        id="coaching_check_backs",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _recurring_occurrences_job,
        trigger=CronTrigger.from_crontab("7 * * * *"),
        id="recurring_occurrences",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _finance_renewals_job,
        trigger=CronTrigger.from_crontab("35 * * * *"),
        id="finance_renewals",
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
    scheduler.add_job(
        _purge_ai_llm_calls_job,
        trigger=CronTrigger.from_crontab("25 4 * * *"),
        id="purge_ai_llm_calls",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _focus_pause_themes_job,
        trigger=CronTrigger.from_crontab("40 3 * * *"),
        id="focus_pause_themes",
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
