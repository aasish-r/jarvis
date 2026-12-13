"""Debounced journal reads (#214, #549) and the nightly retry (#216).

The APScheduler instance is mocked here: the contract under test is *what* is
scheduled (one one-shot job per entry, rescheduled in place, skipped when
nothing changed). The job and the nightly sweep are then exercised directly, so
the ordering that matters — commit, refresh, re-check — is proven without a
live scheduler. The reader is mocked at its interface (``read_entry``): these
tests never reach a model.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.ai.journal_reader import JournalReadResult
from app.core import scheduler as scheduler_module
from app.core.time import today as user_today
from app.domains.journal import service as journal_service
from tests.conftest import test_session as make_session

READ = "app.ai.journal_reader.read_entry"


def _reader(**result) -> AsyncMock:
    return AsyncMock(return_value=JournalReadResult(made_call=True, **result))


@pytest.fixture
def fake_scheduler(monkeypatch):
    """Replace the module's APScheduler instance and record ``add_job`` calls."""
    fake = MagicMock()
    monkeypatch.setattr(scheduler_module, "scheduler", fake)
    return fake


@pytest.fixture
def job_sessions(monkeypatch):
    """Point the scheduler's own sessionmaker at the test database.

    The job and the nightly sweep both import ``async_session`` inside their
    bodies, so patching the module attribute is enough.
    """
    from app.core import db as db_module

    opened: list = []

    @asynccontextmanager
    async def factory():
        async with make_session() as session:
            opened.append(session)
            yield session

    monkeypatch.setattr(db_module, "async_session", factory)
    return opened


# ---- #214: the debounce seam ------------------------------------------------


async def test_content_changing_write_schedules_debounced_extraction(
    db, sample_user, fake_scheduler
):
    entry_date = date(2026, 7, 1)
    before = datetime.now(UTC)

    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Ran five k today.")

    assert fake_scheduler.add_job.call_count == 1
    call = fake_scheduler.add_job.call_args
    assert call.args[0] is scheduler_module._run_journal_extraction_job
    assert call.kwargs["id"] == f"journal_extract:{sample_user.id}:2026-07-01"
    assert call.kwargs["replace_existing"] is True
    assert call.kwargs["max_instances"] == 1
    assert call.kwargs["coalesce"] is True
    assert call.kwargs["kwargs"] == {"user_id": sample_user.id, "entry_date": entry_date}

    run_date = call.kwargs["trigger"].run_date
    assert timedelta(seconds=85) <= run_date - before <= timedelta(seconds=95)


async def test_second_write_reschedules_the_single_job(db, sample_user, fake_scheduler):
    entry_date = date(2026, 7, 1)

    await journal_service.upsert_entry(db, sample_user.id, entry_date, "First pass.")
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Second pass.")

    assert fake_scheduler.add_job.call_count == 2
    ids = {call.kwargs["id"] for call in fake_scheduler.add_job.call_args_list}
    assert ids == {f"journal_extract:{sample_user.id}:2026-07-01"}
    first, second = (
        call.kwargs["trigger"].run_date for call in fake_scheduler.add_job.call_args_list
    )
    assert second >= first


async def test_identical_rewrite_does_not_schedule(db, sample_user, fake_scheduler):
    entry_date = date(2026, 7, 1)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Already read.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.commit()
    fake_scheduler.reset_mock()

    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Already read.")

    assert fake_scheduler.add_job.call_count == 0


# ---- #214: the job body -----------------------------------------------------


async def test_job_reads_the_delta_and_commits(db, sample_user, fake_scheduler, job_sessions):
    entry_date = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Ran 5k before lunch.")
    await db.commit()
    fake_scheduler.reset_mock()

    reader = _reader(notes_created=["n1"])
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    reader.assert_awaited_once()
    assert reader.await_args.args[3] == ["Ran 5k before lunch."]
    assert reader.await_args.kwargs["past_day"] is False
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == "Ran 5k before lunch."
    assert fake_scheduler.add_job.call_count == 0


async def test_unchanged_entry_makes_no_reader_call(db, sample_user, fake_scheduler, job_sessions):
    """AC13: text unchanged since the last read means no AI call and no change."""
    entry_date = await user_today(db, sample_user.id)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Already read.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)
        # A stale entry whose text is back to the snapshot is also a no-op.
        entry.extraction_status = "stale"
        await db.commit()
        await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    reader.assert_not_awaited()
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == "Already read."


async def test_only_the_new_lines_are_targets_and_asked_lines_never(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = await user_today(db, sample_user.id)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Ran 5k.")
    entry.extraction_status = "extracted"
    entry.extracted_content = "Ran 5k."
    await db.commit()
    await journal_service.upsert_entry(
        db,
        sample_user.id,
        entry_date,
        "Ran 5k.\n\nJarvis asked: Still want to renew the passport?\nLet it go, trip is off.",
    )
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    assert reader.await_args.args[3] == ["Let it go, trip is off."]


async def test_an_entry_of_only_asked_lines_makes_no_call(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(
        db, sample_user.id, entry_date, "Jarvis asked: How was the run?\n"
    )
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    reader.assert_not_awaited()
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"


async def test_past_day_entry_reads_as_a_past_day(db, sample_user, fake_scheduler, job_sessions):
    """AC15 (routing): any date but the user's today goes to the reader as past_day."""
    entry_date = (await user_today(db, sample_user.id)) - timedelta(days=3)
    entry = await journal_service.upsert_entry(
        db, sample_user.id, entry_date, "Called Mum on Friday."
    )
    # Written today: the database stamps the real clock, so state it on the test's.
    entry.updated_at = datetime.now(UTC).replace(tzinfo=None)
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    assert reader.await_args.kwargs["past_day"] is True


async def test_job_skips_when_a_run_is_in_flight(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 3)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Mid-flight text.")
    entry.extraction_status = "extracting"
    await db.commit()
    fake_scheduler.reset_mock()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    reader.assert_not_awaited()
    assert fake_scheduler.add_job.call_count == 0


async def test_job_reschedules_when_a_write_landed_mid_run(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 4)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "First thought.")
    await db.commit()
    fake_scheduler.reset_mock()

    async def read_then_write(session, user_id, entry, targets, **kwargs):
        async with make_session() as other:
            await journal_service.upsert_entry(
                other, user_id, entry_date, "First thought.\n\nSecond thought."
            )
            await other.commit()
        return JournalReadResult(made_call=True)

    fake_scheduler.reset_mock()
    with patch(READ, AsyncMock(side_effect=read_then_write)):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    ids = [call.kwargs["id"] for call in fake_scheduler.add_job.call_args_list]
    assert ids and set(ids) == {f"journal_extract:{sample_user.id}:2026-07-04"}


async def test_job_failure_is_swallowed_and_the_entry_marked_failed(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 5)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Will fail.")
    await db.commit()

    with patch(READ, AsyncMock(side_effect=RuntimeError("model outage"))):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "failed"
        assert entry.extracted_content is None


async def test_read_lock_serializes_concurrent_jobs(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 6)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "One entry, two jobs.")
    await db.commit()

    active = 0
    peak = 0

    async def slow_read(*args, **kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.05)
        active -= 1
        return JournalReadResult(made_call=True)

    reader = AsyncMock(side_effect=slow_read)
    with patch(READ, reader):
        await asyncio.gather(
            scheduler_module._run_journal_extraction_job(sample_user.id, entry_date),
            scheduler_module._run_journal_extraction_job(sample_user.id, entry_date),
        )

    assert peak == 1
    assert reader.await_count == 1  # the second job finds nothing new


# ---- #216: the nightly sweep ------------------------------------------------


async def test_nightly_retries_failed_entries(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 7)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Retry me.")
    entry.extraction_status = "failed"
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    assert reader.await_args.args[3] == ["Retry me."]
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"


async def test_nightly_leaves_extracted_entries_alone(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 8)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Already handled.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.commit()
    fake_scheduler.reset_mock()

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    reader.assert_not_awaited()
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
    assert fake_scheduler.add_job.call_count == 0


async def test_nightly_sweep_passes_only_the_users_local_date(monkeypatch):
    """The sweep is today-only: the caller hands it the user's local date, once."""
    extract = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("u1", "Uma", "Asia/Kolkata")]),
        raising=False,
    )
    monkeypatch.setattr(scheduler_module, "extract_journal_for_user", extract, raising=False)
    monkeypatch.setattr(scheduler_module, "mine_journal_for_user", AsyncMock(), raising=False)
    monkeypatch.setattr(
        scheduler_module, "create_next_day_reminder_for_user", AsyncMock(), raising=False
    )

    await scheduler_module._scheduled_reflections_job(now=datetime(2026, 8, 1, 17, 30, tzinfo=UTC))

    extract.assert_awaited_once_with("u1", date(2026, 8, 1))


# ---- #549 review: failed reads leave nothing, late-night writing is today's -----


class _FailsAfterOneWrite:
    """The Assistant's model: step one creates a task, step two raises."""

    def __init__(self):
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        from app.ai.llm import ChatChunk, ToolCall

        self.calls += 1
        if self.calls > 1:
            raise RuntimeError("model outage mid-read")
        yield ChatChunk(
            tool_call=ToolCall(
                id="c1",
                name="tasks__create",
                arguments={"title": "Dentist", "journal_source_line": "Book the dentist."},
            )
        )


class _CreatesOneTask(_FailsAfterOneWrite):
    async def stream_chat(self, messages, system_prompt=None, tools=None):
        from app.ai.llm import ChatChunk, ToolCall

        self.calls += 1
        if self.calls > 1:
            yield ChatChunk(text="Added the dentist.")
            return
        yield ChatChunk(
            tool_call=ToolCall(
                id="c1",
                name="tasks__create",
                arguments={"title": "Dentist", "journal_source_line": "Book the dentist."},
            )
        )


async def _counts(user_id: str) -> dict[str, int]:
    from sqlalchemy import func, select

    from app.domains.assistant_actions.models import AssistantAction
    from app.domains.conversation.models import Conversation
    from app.domains.journal.models import JournalNote
    from app.domains.tasks.models import Task

    async with make_session() as fresh:
        counts = {}
        for name, model in (
            ("tasks", Task),
            ("notes", JournalNote),
            ("actions", AssistantAction),
            ("threads", Conversation),
        ):
            counts[name] = await fresh.scalar(
                select(func.count()).select_from(model).where(model.user_id == user_id)
            )
        return counts


async def test_a_read_that_fails_part_way_keeps_no_partial_write_and_the_retry_applies_once(
    db, sample_user, fake_scheduler, job_sessions, monkeypatch
):
    entry_date = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Book the dentist.")
    await db.commit()
    monkeypatch.setattr("app.ai.assistant.get_assistant_llm", _FailsAfterOneWrite)

    await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "failed"
        assert entry.extracted_content is None
    assert await _counts(sample_user.id) == {"tasks": 0, "notes": 0, "actions": 0, "threads": 0}

    # The nightly sweep retries the same delta; the task is created exactly once.
    monkeypatch.setattr("app.ai.assistant.get_assistant_llm", _CreatesOneTask)
    await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    counts = await _counts(sample_user.id)
    assert (counts["tasks"], counts["notes"], counts["actions"]) == (1, 1, 1)


async def _stamp_last_write(db, entry_id: str, local: datetime) -> None:
    from app.core.models import InputSource
    from app.core.time import to_naive_utc

    await db.execute(
        InputSource.__table__.update()
        .where(InputSource.id == entry_id)
        .values(updated_at=to_naive_utc(local))
    )
    await db.commit()


async def test_a_read_just_after_midnight_treats_late_night_writing_as_that_day(
    db, sample_user, fake_scheduler, job_sessions
):
    from datetime import time

    from app.core.time import user_tz

    today = await user_today(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    tz = await user_tz(db, sample_user.id)
    entry = await journal_service.upsert_entry(db, sample_user.id, yesterday, "Ran 5k tonight.")
    await db.commit()
    await _stamp_last_write(db, entry.id, datetime.combine(yesterday, time(23, 59), tzinfo=tz))

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, yesterday)

    assert reader.await_args.kwargs["past_day"] is False


async def test_writing_on_yesterdays_page_after_midnight_is_a_past_day(
    db, sample_user, fake_scheduler, job_sessions
):
    from datetime import time

    from app.core.time import user_tz

    today = await user_today(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    tz = await user_tz(db, sample_user.id)
    entry = await journal_service.upsert_entry(db, sample_user.id, yesterday, "Ran 5k yesterday.")
    await db.commit()
    await _stamp_last_write(db, entry.id, datetime.combine(today, time(0, 5), tzinfo=tz))

    reader = _reader()
    with patch(READ, reader):
        await scheduler_module._run_journal_extraction_job(sample_user.id, yesterday)

    assert reader.await_args.kwargs["past_day"] is True
