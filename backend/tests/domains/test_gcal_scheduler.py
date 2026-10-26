"""APScheduler wiring + smoke check that gcal routes are registered."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest
from apscheduler.triggers.cron import CronTrigger

from app.core import scheduler as scheduler_module
from app.core.scheduler import (
    _gcal_busy_sync_job,
    _gcal_ping_job,
    _scheduled_reflections_job,
    register_jobs,
    scheduler,
)


def test_scheduler_module_exposes_scheduler_and_register_jobs():
    assert scheduler is not None
    assert callable(register_jobs)


def test_gcal_ping_registered_with_cron_and_safety_flags():
    register_jobs()
    job = scheduler.get_job("gcal_ping")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


def test_gcal_busy_sync_registered_with_cron_and_safety_flags():
    register_jobs()
    job = scheduler.get_job("gcal_busy_sync")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


def test_coaching_check_backs_registered_with_cron_and_safety_flags():
    """#183: overdue-task checks are staged hourly, one run at a time."""
    register_jobs()
    job = scheduler.get_job("coaching_check_backs")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


def test_auto_miss_sweep_is_not_registered():
    """#223: the gesture that ends an item resolves it; no timer flips a block."""
    register_jobs()
    assert scheduler.get_job("auto_miss_sweep") is None


def test_scheduled_reflections_registered_with_cron_and_safety_flags():
    register_jobs()
    job = scheduler.get_job("scheduled_reflections")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


@pytest.mark.asyncio
async def test_reflection_job_generates_daily_and_weekly_only_at_sunday_2200(monkeypatch):
    daily = AsyncMock()
    weekly = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("ist", "Isha", "Asia/Kolkata"), ("utc", "Uma", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "generate_daily_for_user", daily)
    monkeypatch.setattr(scheduler_module, "generate_weekly_for_user", weekly)

    await _scheduled_reflections_job(now=datetime(2026, 8, 2, 16, 30, tzinfo=UTC))

    daily.assert_awaited_once_with("ist", date(2026, 8, 2), "Isha")
    weekly.assert_awaited_once_with("ist", date(2026, 7, 27))


@pytest.mark.asyncio
async def test_reflection_job_extracts_current_journal_and_reminds_at_2300(monkeypatch):
    extract = AsyncMock()
    backlog = AsyncMock()
    reminder = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("ist", "Isha", "Asia/Kolkata")]),
    )
    monkeypatch.setattr(scheduler_module, "extract_journal_for_user", extract, raising=False)
    monkeypatch.setattr(scheduler_module, "extract_journal_backlog", backlog, raising=False)
    monkeypatch.setattr(
        scheduler_module, "create_next_day_reminder_for_user", reminder, raising=False
    )

    await _scheduled_reflections_job(now=datetime(2026, 8, 1, 17, 30, tzinfo=UTC))

    extract.assert_awaited_once_with("ist", date(2026, 8, 1))
    backlog.assert_awaited_once_with("ist")
    reminder.assert_awaited_once_with("ist", date(2026, 8, 2))


@pytest.mark.asyncio
async def test_a_backlog_failure_does_not_cost_the_next_day_reminder(monkeypatch):
    reminder = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("ist", "Isha", "Asia/Kolkata")]),
    )
    monkeypatch.setattr(scheduler_module, "extract_journal_for_user", AsyncMock(), raising=False)
    monkeypatch.setattr(
        scheduler_module,
        "extract_journal_backlog",
        AsyncMock(side_effect=RuntimeError("backlog down")),
        raising=False,
    )
    monkeypatch.setattr(
        scheduler_module, "create_next_day_reminder_for_user", reminder, raising=False
    )

    await _scheduled_reflections_job(now=datetime(2026, 8, 1, 17, 30, tzinfo=UTC))

    reminder.assert_awaited_once_with("ist", date(2026, 8, 2))


@pytest.mark.asyncio
async def test_first_of_month_job_generates_previous_month(monkeypatch):
    monthly = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("ist", "Isha", "Asia/Kolkata")]),
    )
    monkeypatch.setattr(scheduler_module, "generate_daily_for_user", AsyncMock())
    monkeypatch.setattr(scheduler_module, "generate_weekly_for_user", AsyncMock())
    monkeypatch.setattr(scheduler_module, "generate_monthly_for_user", monthly)

    await _scheduled_reflections_job(now=datetime(2026, 8, 1, 16, 30, tzinfo=UTC))

    monthly.assert_awaited_once_with("ist", date(2026, 7, 1), "Isha")


@pytest.mark.asyncio
async def test_utc_first_of_month_job_generates_previous_month(monkeypatch):
    monthly = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("utc", "Uma", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "generate_daily_for_user", AsyncMock())
    monkeypatch.setattr(scheduler_module, "generate_weekly_for_user", AsyncMock())
    monkeypatch.setattr(scheduler_module, "generate_monthly_for_user", monthly)

    await _scheduled_reflections_job(now=datetime(2026, 8, 1, 22, 0, tzinfo=UTC))

    monthly.assert_awaited_once_with("utc", date(2026, 7, 1), "Uma")


@pytest.mark.asyncio
async def test_reflection_job_continues_after_one_user_fails(monkeypatch):
    daily = AsyncMock(side_effect=[RuntimeError("boom"), None])
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("one", "One", "UTC"), ("two", "Two", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "generate_daily_for_user", daily)
    monkeypatch.setattr(scheduler_module, "generate_weekly_for_user", AsyncMock())

    await _scheduled_reflections_job(now=datetime(2026, 8, 2, 22, 0, tzinfo=UTC))

    assert daily.await_count == 2


@pytest.mark.asyncio
async def test_weekly_generation_creates_inbox_item_only_for_new_summary(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import db as db_module
    from app.domains.notifications import service as notifications_service
    from app.domains.weekly_summaries import service as weekly_service

    session = SimpleNamespace(commit=AsyncMock())

    @asynccontextmanager
    async def session_factory():
        yield session

    create_ready = AsyncMock()
    monkeypatch.setattr(db_module, "async_session", session_factory)
    monkeypatch.setattr(
        weekly_service,
        "generate_if_missing",
        AsyncMock(return_value=(SimpleNamespace(id="summary-id"), True)),
    )
    monkeypatch.setattr(notifications_service, "create_weekly_ready", create_ready)

    await scheduler_module.generate_weekly_for_user("user-id", date(2026, 7, 27))

    create_ready.assert_awaited_once_with(session, "user-id", date(2026, 7, 27), "summary-id")


@pytest.mark.asyncio
async def test_gcal_ping_job_invokes_ping_all_connections(monkeypatch):
    fake_ping = AsyncMock()
    # The job lazy-imports ping_all_connections inside the function body so we
    # patch the actual module attribute the import resolves to.
    from app.domains.gcal import service as gcal_service

    monkeypatch.setattr(gcal_service, "ping_all_connections", fake_ping)

    await _gcal_ping_job()

    fake_ping.assert_called_once()


@pytest.mark.asyncio
async def test_gcal_ping_job_swallows_errors(monkeypatch):
    """Pitfall 10: a failing job must not crash the scheduler."""

    async def _boom(db):
        raise RuntimeError("boom")

    from app.domains.gcal import service as gcal_service

    monkeypatch.setattr(gcal_service, "ping_all_connections", _boom)

    # Should NOT raise.
    await _gcal_ping_job()


@pytest.mark.asyncio
async def test_gcal_busy_sync_job_invokes_sync_all_connections(monkeypatch):
    fake_sync = AsyncMock()
    from app.domains.gcal import service as gcal_service

    monkeypatch.setattr(gcal_service, "sync_all_connections", fake_sync)

    await _gcal_busy_sync_job()

    fake_sync.assert_called_once()


@pytest.mark.asyncio
async def test_gcal_busy_sync_job_swallows_errors(monkeypatch):
    """Pitfall 10: a failing job must not crash the scheduler."""

    async def _boom(db):
        raise RuntimeError("boom")

    from app.domains.gcal import service as gcal_service

    monkeypatch.setattr(gcal_service, "sync_all_connections", _boom)

    # Should NOT raise.
    await _gcal_busy_sync_job()


def test_gcal_router_exports_expected_paths():
    """Smoke: the exported GCal routers expose the HTTP contract main.py includes."""
    from app.domains.gcal.router import oauth_callback_router, router

    paths = {getattr(r, "path", None) for r in [*router.routes, *oauth_callback_router.routes]}
    assert "/api/gcal/connection" in paths
    assert "/auth/google/callback" in paths
    assert "/api/gcal/calendars" in paths
    assert "/api/gcal/connect" in paths


def test_scheduler_module_logger_present():
    """Defensive — module exposes logger so tests can spy if needed."""
    assert hasattr(scheduler_module, "logger")


# --- #247: the hourly per-user-local recurring-occurrences job ---------------


def test_recurring_occurrences_registered_hourly_with_safety_flags():
    register_jobs()
    job = scheduler.get_job("recurring_occurrences")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True
    # ``7 * * * *``: seven minutes past every hour (users' local midnights differ).
    trigger = str(job.trigger)
    assert "minute='7'" in trigger
    assert "hour='*'" in trigger


@pytest.mark.asyncio
async def test_recurring_occurrences_job_uses_each_users_local_day(monkeypatch):
    sync = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(
            return_value=[
                ("ist", "Isha", "Asia/Kolkata"),
                ("la", "Lee", "America/Los_Angeles"),
            ]
        ),
    )
    monkeypatch.setattr(scheduler_module, "materialize_recurring_for_user", sync)

    # 02:07 UTC is 07:37 on Oct 21 in Kolkata but 19:07 on Oct 20 in Los Angeles.
    await scheduler_module._recurring_occurrences_job(now=datetime(2026, 10, 21, 2, 7, tzinfo=UTC))

    assert sync.await_args_list == [
        call("ist", date(2026, 10, 21)),
        call("la", date(2026, 10, 20)),
    ]


@pytest.mark.asyncio
async def test_recurring_occurrences_job_continues_after_one_user_fails(monkeypatch):
    """A missed run self-heals; one user's failure must not cost the others."""
    sync = AsyncMock(side_effect=[RuntimeError("boom"), None])
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("one", "One", "UTC"), ("two", "Two", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "materialize_recurring_for_user", sync)

    # Should NOT raise.
    await scheduler_module._recurring_occurrences_job(now=datetime(2026, 10, 21, 2, 7, tzinfo=UTC))

    assert sync.await_count == 2


@pytest.mark.asyncio
async def test_materialize_recurring_for_user_runs_both_steps_and_commits(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import db as db_module
    from app.domains.tasks import auto_skip as auto_skip_module
    from app.domains.tasks import materialization as materialization_module

    session = SimpleNamespace(commit=AsyncMock())
    materialize = AsyncMock(return_value=3)
    auto_skip = AsyncMock(return_value=2)

    @asynccontextmanager
    async def session_factory():
        yield session

    monkeypatch.setattr(db_module, "async_session", session_factory)
    monkeypatch.setattr(materialization_module, "materialize_occurrences", materialize)
    monkeypatch.setattr(auto_skip_module, "auto_skip_missed_occurrences", auto_skip)

    await scheduler_module.materialize_recurring_for_user("user-id", date(2026, 10, 21))

    materialize.assert_awaited_once_with(
        session, "user-id", through=date(2026, 10, 21), emit_effect=True
    )
    auto_skip.assert_awaited_once_with(session, "user-id", emit_effect=True)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_job_materializes_and_marks_missed_for_an_unopened_app(db, sample_user, monkeypatch):
    """The job alone keeps the trail honest: today exists, old days are Missed."""
    from contextlib import asynccontextmanager

    from sqlalchemy import select

    from app.core import db as db_module
    from app.core.time import today as today_helper
    from app.domains.tasks.models import Task, TaskSeries

    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=5)
    series = TaskSeries(
        user_id=sample_user.id,
        title="Work out",
        priority=3,
        life_area="personal",
        source="manual",
        freq="daily",
        interval=1,
        start_date=start,
        materialized_through=start - timedelta(days=1),
    )
    db.add(series)
    await db.flush()

    @asynccontextmanager
    async def session_factory():
        yield db

    monkeypatch.setattr(db_module, "async_session", session_factory)

    await scheduler_module.materialize_recurring_for_user(sample_user.id, today_d)

    rows = list(
        (
            await db.execute(
                select(Task).where(Task.series_id == series.id).order_by(Task.scheduled_date)
            )
        )
        .scalars()
        .all()
    )
    assert [row.scheduled_date for row in rows] == [
        start + timedelta(days=offset) for offset in range(6)
    ]
    grace_cutoff = today_d - timedelta(days=2)
    missed = [row for row in rows if row.scheduled_date <= grace_cutoff]
    still_open = [row for row in rows if row.scheduled_date > grace_cutoff]
    assert missed and all(row.status == "skipped" and row.missed for row in missed)
    assert [row.scheduled_date for row in still_open] == [
        today_d - timedelta(days=1),
        today_d,
    ]
    assert all(row.status == "scheduled" for row in still_open)
