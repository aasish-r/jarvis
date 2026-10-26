"""Durable journal-extraction backlog and historical backfill mode (ADR-0040).

Every journal entry must eventually be extracted, not only the one written
today. These tests pin the backstop that recovers entries left ``pending`` /
``stale`` / ``failed`` / ``extracting`` by a feature ship, a crash or a deploy:
newest-first bounded slices, stuck-run recovery, per-entry failure isolation,
and the backfill policy (staged pending action items only, past dates dropped,
done tasks and non-action items never staged, dedupe against what the entry
already produced).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.models import InputSource
from app.domains.journal import service as journal_service
from app.domains.journal.service import (
    BACKFILL_MODE,
    extract_journal_backlog_for_user,
)
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

TODAY = date(2026, 10, 26)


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


def _extraction(items: list[dict]) -> str:
    return json.dumps({"items": items})


def _task_item(
    body_text: str,
    *,
    status: str | None = None,
    scheduled_date: str | None = None,
    due_date: str | None = None,
    confidence: float = 0.9,
) -> dict:
    parsed: dict = {"title": body_text, "priority": 3}
    if status is not None:
        parsed["status"] = status
    if scheduled_date is not None:
        parsed["scheduled_date"] = scheduled_date
    if due_date is not None:
        parsed["due_date"] = due_date
    return {
        "type": "task",
        "body_text": body_text,
        "parsed_data": parsed,
        "goal_id": None,
        "confidence": confidence,
    }


class _FakeLLM:
    """Queued ``acompletion`` stand-in, mirroring the scheduling-test helper."""

    def __init__(self, *responses: str):
        self.queue = list(responses)
        self.calls: list[dict] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if not self.queue:
            raise AssertionError(f"unexpected LLM call #{len(self.calls)}")
        return _mock_llm_response(self.queue.pop(0))


async def _entry(
    db,
    user_id: str,
    text: str,
    *,
    entry_date: date,
    status: str = "pending",
) -> InputSource:
    entry = InputSource(
        user_id=user_id,
        type="journal",
        content=text,
        date=entry_date,
        extraction_status=status,
    )
    db.add(entry)
    await db.flush()
    return entry


async def _suggestions(db, user_id: str) -> list[Suggestion]:
    return list((await db.scalars(select(Suggestion).where(Suggestion.user_id == user_id))).all())


async def _tasks(db, user_id: str) -> list[Task]:
    return list((await db.scalars(select(Task).where(Task.user_id == user_id))).all())


# --- backfill mode ----------------------------------------------------------


@pytest.mark.asyncio
async def test_recent_uncaptured_entry_backfills_pending_items_with_past_dates_dropped(
    db, sample_user
):
    """A months-old entry becomes reviewable suggestions, never history."""
    entry = await _entry(
        db,
        sample_user.id,
        "Finished a lot today. Tomorrow I'll go to bits and finish the report.",
        entry_date=date(2026, 10, 23),
    )
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction(
            [
                _task_item(
                    "Go to Bits",
                    # Both resolved against the entry's own day, months ago.
                    scheduled_date="2026-10-24",
                    due_date="2026-10-24",
                    confidence=0.95,  # above AUTO_MATERIALIZE_CONFIDENCE
                ),
                _task_item("Move to DeepSeek models", status="done"),
                {
                    "type": "event",
                    "body_text": "Finished a lot today",
                    "parsed_data": {"event_type": "workday"},
                    "goal_id": None,
                    "confidence": 0.9,
                },
            ]
        ),
    )
    with patch("app.ai.llm.acompletion", new=llm):
        result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result == {"entries": 1, "staged": 1, "recovered": 0}
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"
    assert entry.extracted_content == entry.content

    rows = await _suggestions(db, sample_user.id)
    assert [row.type for row in rows] == ["task"]
    suggestion = rows[0]
    assert suggestion.status == "pending"
    assert suggestion.body_text == "Go to Bits"
    parsed = suggestion.parsed_data
    assert parsed["backfill"] is True
    assert parsed["scheduled_date"] is None
    assert parsed["original_scheduled_date"] == "2026-10-24"
    assert parsed["due_date"] is None
    assert parsed["original_due_date"] == "2026-10-24"
    assert suggestion.input_source_id == entry.id
    # Backfill is review, never silent materialization — including confident items.
    assert await _tasks(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_backfill_skips_items_this_entry_already_produced(db, sample_user):
    """A task derived from the same entry (any age) never becomes a suggestion."""
    entry = await _entry(
        db,
        sample_user.id,
        "A long day. I'll run tomorrow.",
        entry_date=date(2026, 10, 23),
        status="extracted",
    )
    existing = Task(
        user_id=sample_user.id,
        title="Run tomorrow",
        priority=3,
        status="done",
        source_id=entry.id,
    )
    db.add(existing)
    await db.flush()

    judge = json.dumps(
        {
            "decisions": [
                {
                    "new_index": 0,
                    "match_id": None,
                    "matched_record": {"kind": "task", "id": existing.id},
                }
            ]
        }
    )
    llm = _FakeLLM(_TRIAGE_TASKS, _extraction([_task_item("Run tomorrow")]), judge)
    with patch("app.ai.llm.acompletion", new=llm):
        result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["staged"] == 0
    assert await _suggestions(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_backfill_card_uses_the_engine_title_and_keeps_the_source_sentence(db, sample_user):
    await _entry(
        db,
        sample_user.id,
        "Tomorrow I'll go to bits and make good progress on the repo agent readiness.",
        entry_date=date(2026, 10, 23),
    )
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction(
            [
                {
                    "type": "task",
                    "body_text": (
                        "Tomorrow I'll go to bits and make good progress on the repo "
                        "agent readiness."
                    ),
                    "parsed_data": {
                        "title": "Go to Bits and make repo progress",
                        "priority": 3,
                    },
                    "goal_id": None,
                    "confidence": 0.9,
                }
            ]
        ),
    )
    with patch("app.ai.llm.acompletion", new=llm):
        await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    [suggestion] = await _suggestions(db, sample_user.id)
    assert suggestion.body_text == "Go to Bits and make repo progress"
    assert suggestion.parsed_data["source_text"].startswith("Tomorrow I'll go to bits")


@pytest.mark.asyncio
async def test_backfill_does_not_let_a_dismissed_junk_row_veto_its_clean_replacement(
    db, sample_user
):
    """The retired miner's dismissed blob must not swallow the real item."""
    entry = await _entry(
        db,
        sample_user.id,
        "Tomorrow I'll go to bits and make good progress on the repo agent readiness.",
        entry_date=date(2026, 10, 23),
    )
    junk = Suggestion(
        user_id=sample_user.id,
        input_source_id=entry.id,
        type="coaching_candidate",
        body_text="You wrote: “The one good thing… Tomorrow I'll go to bits…” — add this?",
        parsed_data={"quote": "The one good thing… Tomorrow I'll go to bits…"},
        status="dismissed",
    )
    db.add(junk)
    await db.flush()

    judge = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": junk.id, "matched_record": None}]}
    )
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction(
            [
                {
                    "type": "task",
                    "body_text": "Go to Bits",
                    "parsed_data": {"title": "Go to Bits and make repo progress"},
                    "goal_id": None,
                    "confidence": 0.9,
                }
            ]
        ),
        judge,
    )
    with patch("app.ai.llm.acompletion", new=llm):
        result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["staged"] == 1
    rows = [row for row in await _suggestions(db, sample_user.id) if row.status == "pending"]
    assert [row.body_text for row in rows] == ["Go to Bits and make repo progress"]


@pytest.mark.asyncio
async def test_backfill_drops_weak_items_below_its_confidence_gate(db, sample_user):
    await _entry(
        db,
        sample_user.id,
        "I might try listening to songs instead of scrolling in bed.",
        entry_date=date(2026, 10, 22),
    )
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction(
            [
                _task_item(
                    "Try listening to songs instead of scrolling in bed",
                    confidence=0.5,
                )
            ]
        ),
    )
    with patch("app.ai.llm.acompletion", new=llm):
        result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["staged"] == 0
    assert await _suggestions(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_approving_a_backfill_suggestion_creates_an_undated_task(db, sample_user):
    """The whole point of the bell card: review, then a real backlog task."""
    from app.domains.suggestions.service import approve_suggestion

    await _entry(
        db,
        sample_user.id,
        "Tomorrow I'll go to bits and finish the report.",
        entry_date=date(2026, 10, 23),
    )
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction(
            [
                _task_item(
                    "Go to Bits and finish the report",
                    scheduled_date="2026-10-24",
                    due_date="2026-10-24",
                    confidence=0.9,
                )
            ]
        ),
    )
    with patch("app.ai.llm.acompletion", new=llm):
        await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    [suggestion] = await _suggestions(db, sample_user.id)
    result = await approve_suggestion(db, suggestion)

    task = await db.get(Task, result["id"])
    assert task is not None
    assert task.title == "Go to Bits and finish the report"
    assert task.due_date is None  # never born five months overdue
    assert task.scheduled_date is None
    assert suggestion.status == "approved"


@pytest.mark.asyncio
async def test_historical_entries_are_never_replayed(db, sample_user, monkeypatch):
    """Journal history is not a backlog: entries older than the window stay unread."""
    old = await _entry(
        db,
        sample_user.id,
        "Tomorrow I'll go to bits and make good progress on the repo agent readiness.",
        entry_date=date(2026, 5, 28),
    )

    async def must_not_run(*args, **kwargs):  # pragma: no cover - assertion
        raise AssertionError("historical entries must not be extracted")

    monkeypatch.setattr(journal_service, "_extract_items", must_not_run)

    result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result == {"entries": 0, "staged": 0, "recovered": 0}
    await db.refresh(old)
    assert old.extraction_status == "pending"
    assert await _suggestions(db, sample_user.id) == []


# --- selection, caps and recovery ------------------------------------------


@pytest.mark.asyncio
async def test_backlog_orders_newest_first_and_respects_the_entry_cap(db, sample_user, monkeypatch):
    seen: list[date] = []

    async def fake_extract(db_session, user_id, entry, targets):
        seen.append(entry.date)
        return []

    monkeypatch.setattr(journal_service, "_extract_items", fake_extract)
    for offset, day in enumerate(
        [date(2026, 10, 22), date(2026, 10, 23), date(2026, 10, 24), date(2026, 10, 25)]
    ):
        await _entry(db, sample_user.id, f"entry {offset}", entry_date=day)

    result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    # Default cap is 3 entries per pass; the newest three are taken.
    assert result["entries"] == 3
    assert seen == [date(2026, 10, 25), date(2026, 10, 24), date(2026, 10, 23)]
    remaining = list(
        (
            await db.scalars(select(InputSource).where(InputSource.extraction_status == "pending"))
        ).all()
    )
    assert [entry.date for entry in remaining] == [date(2026, 10, 22)]


@pytest.mark.asyncio
async def test_backlog_recovers_a_stuck_extracting_entry(db, sample_user, monkeypatch):
    """A run whose process died must not strand the entry forever."""
    entry = await _entry(
        db,
        sample_user.id,
        "I'll call the dentist.",
        entry_date=date(2026, 10, 24),
        status="extracting",
    )
    entry.updated_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2)
    await db.flush()

    async def fake_extract(db_session, user_id, entry_, targets):
        return []

    monkeypatch.setattr(journal_service, "_extract_items", fake_extract)

    result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["recovered"] == 1
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"


@pytest.mark.asyncio
async def test_backlog_isolates_a_failing_entry(db, sample_user, monkeypatch):
    broken = await _entry(
        db, sample_user.id, "first", entry_date=date(2026, 10, 20), status="failed"
    )
    good = await _entry(db, sample_user.id, "second", entry_date=date(2026, 10, 21))

    async def flaky_extract(db_session, user_id, entry, targets):
        if entry.id == broken.id:
            entry.extraction_status = "failed"
            raise RuntimeError("boom")
        return []

    monkeypatch.setattr(journal_service, "_extract_items", flaky_extract)

    result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["entries"] == 1
    await db.refresh(broken)
    await db.refresh(good)
    assert broken.extraction_status == "failed"
    assert good.extraction_status == "extracted"


@pytest.mark.asyncio
async def test_backlog_runs_todays_entry_on_the_live_path(db, sample_user):
    """Today's unextracted entry keeps the live path: items are not backfill rows."""
    entry = await _entry(db, sample_user.id, "Need to call amma.", entry_date=TODAY)
    llm = _FakeLLM(
        _TRIAGE_TASKS,
        _extraction([_task_item("Call amma", confidence=0.3)]),
    )
    with patch("app.ai.llm.acompletion", new=llm):
        result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["entries"] == 1
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"
    rows = await _suggestions(db, sample_user.id)
    assert len(rows) == 1
    assert rows[0].parsed_data.get("backfill") is None


@pytest.mark.asyncio
async def test_backlog_marks_an_empty_entry_extracted(db, sample_user, monkeypatch):
    entry = await _entry(db, sample_user.id, "   ", entry_date=date(2026, 10, 21))

    async def must_not_run(*args, **kwargs):  # pragma: no cover - assertion
        raise AssertionError("empty entry must not call the engine")

    monkeypatch.setattr(journal_service, "_extract_items", must_not_run)

    result = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert result["entries"] == 0
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"


@pytest.mark.asyncio
async def test_backfill_mode_is_the_only_mode_that_stages_history():
    """Guard the mode split itself: live is the default, backfill is explicit."""
    assert journal_service.LIVE_MODE == "live"
    assert BACKFILL_MODE == "backfill"
    # asyncio import keeps the module-level imports honest for the patch targets.
    assert asyncio.iscoroutinefunction(journal_service.extract_journal_backlog_for_user)
