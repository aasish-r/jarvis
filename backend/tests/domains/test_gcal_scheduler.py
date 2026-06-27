"""APScheduler wiring + smoke check that gcal routes are registered."""

from __future__ import annotations

from importlib import reload
from unittest.mock import AsyncMock

import pytest
from apscheduler.triggers.cron import CronTrigger

from app.core import scheduler as scheduler_module
from app.core.scheduler import (
    _gcal_ping_job,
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


def test_gcal_routes_registered_in_main_app():
    """Smoke: /api/gcal/connection + /auth/google/callback resolve in app.routes."""
    import app.domains.gcal.router as gcal_router_module
    import app.main as main_module

    reload(gcal_router_module)
    app = reload(main_module).app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/gcal/connection" in paths
    assert "/auth/google/callback" in paths
    assert "/api/gcal/calendars" in paths
    assert "/api/gcal/connect" in paths


def test_scheduler_module_logger_present():
    """Defensive — module exposes logger so tests can spy if needed."""
    assert hasattr(scheduler_module, "logger")
