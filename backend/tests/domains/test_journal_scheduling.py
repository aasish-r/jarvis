"""Debounced journal extraction scheduling (#214) and the nightly retry (#216).

The APScheduler instance is mocked here: the contract under test is *what* is
scheduled (one one-shot job per entry, rescheduled in place, skipped when
nothing changed). The job and the nightly sweep are then exercised directly, so
the ordering that matters — commit, refresh, re-check — is proven without a
live scheduler.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from app.core import scheduler as scheduler_module
from app.domains.journal import service as journal_service
from app.domains.suggestions.models import Suggestion
from tests.conftest import test_session as make_session


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


_TRIAGE_TASKS = json.dumps(
    {
        "has_tasks": True,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
    }
)

# A judge that matches nothing: each item becomes its own suggestion.
_JUDGE_NO_MATCH = json.dumps({"decisions": []})


def _extract_json(body_text: str) -> str:
    return json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": body_text,
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                    # Below the 0.70 materialization gate, so the item is staged
                    # as a pending suggestion: these tests are about scheduling,
                    # not about materializing a task.
                    "confidence": 0.3,
                }
            ]
        }
    )


class _FakeLLM:
    """Queued ``acompletion`` stand-in, counting the calls it served.

    ``on_call`` receives the 1-based call number so a test can act mid-run
    (call 1 is triage, call 2 the extraction itself, later calls are the judge).
    """

    def __init__(self, *responses: str, delay: float = 0.0, on_call=None):
        self.queue = list(responses)
        self.calls: list[dict] = []
        self.delay = delay
        self.on_call = on_call

    async def __call__(self, **kwargs):
        if self.delay:
            await asyncio.sleep(self.delay)
        self.calls.append(kwargs)
        if self.on_call is not None:
            await self.on_call(len(self.calls))
        if not self.queue:
            raise AssertionError(f"unexpected LLM call #{len(self.calls)}")
        return _mock_llm_response(self.queue.pop(0))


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


async def test_job_extracts_the_delta_and_commits(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 2)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Need to call amma.")
    await db.commit()
    fake_scheduler.reset_mock()

    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("Call amma"))
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    # Committed, not just flushed: a fresh session sees the whole run.
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry is not None
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == "Need to call amma."
        suggestions = (
            await fresh.scalars(select(Suggestion).where(Suggestion.user_id == sample_user.id))
        ).all()
        assert [s.body_text for s in suggestions] == ["Call amma"]

    # Nothing changed during the run, so no follow-up debounce.
    assert fake_scheduler.add_job.call_count == 0


async def test_job_skips_when_a_run_is_in_flight(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 3)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Mid-flight text.")
    entry.extraction_status = "extracting"
    await db.commit()
    fake_scheduler.reset_mock()

    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("Call amma"))
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    assert llm.calls == []
    assert fake_scheduler.add_job.call_count == 0


async def test_job_reschedules_when_a_write_landed_mid_run(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 4)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "First pass.")
    await db.commit()

    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("First pass"))
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extracted_content == "First pass."

    fake_scheduler.reset_mock()

    # A new write schedules the debounced run; the write hook is the only source.
    await journal_service.append_entry(db, sample_user.id, entry_date, "Second pass.")
    await db.commit()
    assert fake_scheduler.add_job.call_count == 1

    mid_run_calls: list[int] = []

    async def _write_mid_run(call_number: int) -> None:
        if call_number != 2 or mid_run_calls:
            return
        await journal_service.append_entry(
            job_sessions[-1], sample_user.id, entry_date, "Third pass."
        )
        mid_run_calls.append(fake_scheduler.add_job.call_count)

    # Existing suggestion from the first run means the judge is consulted too.
    llm = _FakeLLM(
        _TRIAGE_TASKS, _extract_json("Second pass"), _JUDGE_NO_MATCH, on_call=_write_mid_run
    )
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    # The mid-run append scheduled once on its own (from the write hook)...
    assert mid_run_calls == [2]
    # ...and the post-run re-check, read after the commit, added exactly one more.
    assert fake_scheduler.add_job.call_count == mid_run_calls[0] + 1

    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == "First pass.\n\n---\nSecond pass."
        assert entry.content.endswith("Third pass.")

    # The rescheduled run picks up the delta that landed mid-run.
    fake_scheduler.reset_mock()
    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("Third pass"), _JUDGE_NO_MATCH)
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == entry.content
    assert fake_scheduler.add_job.call_count == 0


async def test_job_failure_is_swallowed_and_logged(
    db, sample_user, fake_scheduler, job_sessions, monkeypatch
):
    entry_date = date(2026, 7, 5)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Anything at all.")
    await db.commit()

    # A logger spy rather than caplog: the contract is "logged, not raised", and
    # it must hold regardless of how a worker process configured logging.
    fake_logger = MagicMock()
    monkeypatch.setattr(scheduler_module, "logger", fake_logger)

    calls: list[dict] = []

    async def _boom(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("engine down")

    with patch("app.ai.llm.acompletion", side_effect=_boom):
        # Pitfall 10: the job never raises into the scheduler.
        await scheduler_module._run_journal_extraction_job(sample_user.id, entry_date)

    assert len(calls) == 1
    fake_logger.exception.assert_called_once()
    assert "Journal extraction job failed" in fake_logger.exception.call_args.args[0]
    assert fake_logger.exception.call_args.args[1:] == (
        sample_user.id,
        entry_date,
    )

    # The failed marker survives the job session: the nightly sweep can retry it.
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "failed"
        assert entry.extracted_content is None


async def test_extraction_lock_serializes_concurrent_jobs(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 6)
    await journal_service.upsert_entry(db, sample_user.id, entry_date, "Need to call amma.")
    await db.commit()
    fake_scheduler.reset_mock()

    in_flight = 0
    max_in_flight = 0
    real_get_entry = journal_service.get_entry

    async def tracked_get_entry(db_, user_id, entry_date_):
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            # Give an unserialized second run the chance to overlap.
            await asyncio.sleep(0.02)
            return await real_get_entry(db_, user_id, entry_date_)
        finally:
            in_flight -= 1

    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("Call amma"), delay=0.05)
    with (
        patch("app.ai.llm.acompletion", new=llm),
        patch.object(journal_service, "get_entry", tracked_get_entry),
    ):
        await asyncio.gather(
            scheduler_module._run_journal_extraction_job(sample_user.id, entry_date),
            scheduler_module._run_journal_extraction_job(sample_user.id, entry_date),
        )

    assert max_in_flight == 1
    # The second run found nothing new and skipped instead of extracting twice.
    assert len(llm.calls) == 2

    async with make_session() as fresh:
        suggestions = (
            await fresh.scalars(select(Suggestion).where(Suggestion.user_id == sample_user.id))
        ).all()
    assert len(suggestions) == 1


# ---- #216: the nightly sweep ------------------------------------------------


async def test_nightly_retries_failed_entries(db, sample_user, fake_scheduler, job_sessions):
    entry_date = date(2026, 7, 7)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Need to call amma.")
    entry.extraction_status = "failed"
    await db.commit()
    fake_scheduler.reset_mock()

    llm = _FakeLLM(_TRIAGE_TASKS, _extract_json("Call amma"))
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    assert len(llm.calls) == 2
    async with make_session() as fresh:
        entry = await journal_service.get_entry(fresh, sample_user.id, entry_date)
        assert entry.extraction_status == "extracted"
        assert entry.extracted_content == "Need to call amma."


async def test_nightly_leaves_extracted_entries_alone(
    db, sample_user, fake_scheduler, job_sessions
):
    entry_date = date(2026, 7, 8)
    entry = await journal_service.upsert_entry(db, sample_user.id, entry_date, "Already handled.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.commit()
    fake_scheduler.reset_mock()

    llm = _FakeLLM()
    with patch("app.ai.llm.acompletion", new=llm):
        await scheduler_module.extract_journal_for_user(sample_user.id, entry_date)

    assert llm.calls == []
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
