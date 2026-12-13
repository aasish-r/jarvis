"""Durable journal read backlog (ADR-0040, #549).

Every recent journal entry must eventually be read, not only the one written
today. These tests pin the backstop that recovers entries left ``pending`` /
``stale`` / ``failed`` / ``extracting`` by a feature ship, a crash or a deploy:
newest-first bounded slices, stuck-run recovery, per-entry failure isolation,
and the past-day rule (an older entry reads as a past day, so it only proposes
needs-your-OK notes). The reader is mocked at its interface.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.journal_reader import JournalReadResult
from app.config import settings
from app.core.models import InputSource
from app.domains.journal.service import extract_journal_backlog_for_user

TODAY = date(2026, 10, 26)
READ = "app.ai.journal_reader.read_entry"


def _reader(**result) -> AsyncMock:
    return AsyncMock(return_value=JournalReadResult(made_call=True, **result))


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


async def _status(db, entry_id: str) -> tuple[str, str | None]:
    await db.rollback()
    entry = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
    await db.refresh(entry)
    return entry.extraction_status, entry.extracted_content


@pytest.mark.asyncio
async def test_today_reads_live_and_an_older_entry_reads_as_a_past_day(db, sample_user):
    today_entry = await _entry(db, sample_user.id, "Ran 5k.", entry_date=TODAY)
    old_entry = await _entry(db, sample_user.id, "Call Mum.", entry_date=TODAY - timedelta(days=2))
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["entries"] == 2
    past_day = {call.args[2].id: call.kwargs["past_day"] for call in reader.await_args_list}
    assert past_day == {today_entry.id: False, old_entry.id: True}
    assert (await _status(db, today_entry.id))[0] == "extracted"
    assert (await _status(db, old_entry.id)) == ("extracted", "Call Mum.")


@pytest.mark.asyncio
async def test_history_beyond_the_window_is_never_read(db, sample_user):
    ancient = await _entry(
        db,
        sample_user.id,
        "Long ago.",
        entry_date=TODAY - timedelta(days=settings.journal_backlog_max_age_days + 1),
    )
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    reader.assert_not_awaited()
    assert (await _status(db, ancient.id))[0] == "pending"


@pytest.mark.asyncio
async def test_backlog_orders_newest_first_and_respects_the_entry_cap(db, sample_user):
    cap = settings.journal_backlog_entries_per_pass
    entries = [
        await _entry(db, sample_user.id, f"Day {i}.", entry_date=TODAY - timedelta(days=i))
        for i in range(cap + 2)
    ]
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["entries"] == cap
    read_ids = [call.args[2].id for call in reader.await_args_list]
    assert read_ids == [e.id for e in entries[:cap]]
    assert (await _status(db, entries[cap].id))[0] == "pending"


@pytest.mark.asyncio
async def test_backlog_stops_once_the_note_cap_is_reached(db, sample_user, monkeypatch):
    monkeypatch.setattr(settings, "journal_backlog_items_per_pass", 2)
    first = await _entry(db, sample_user.id, "One.", entry_date=TODAY)
    second = await _entry(db, sample_user.id, "Two.", entry_date=TODAY - timedelta(days=1))
    await db.commit()

    reader = _reader(notes_created=["a", "b"])
    with patch(READ, reader):
        summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["entries"] == 1
    assert summary["staged"] == 2
    assert (await _status(db, first.id))[0] == "extracted"
    assert (await _status(db, second.id))[0] == "pending"


@pytest.mark.asyncio
async def test_backlog_recovers_a_stuck_extracting_entry(db, sample_user):
    stuck = await _entry(
        db, sample_user.id, "Crashed mid-run.", entry_date=TODAY, status="extracting"
    )
    fresh = await _entry(
        db,
        sample_user.id,
        "In flight now.",
        entry_date=TODAY - timedelta(days=1),
        status="extracting",
    )
    await db.commit()
    stuck_id, fresh_id = stuck.id, fresh.id
    # ``updated_at`` is stamped on flush; set the old stamp after the first commit.
    now = datetime.now(UTC).replace(tzinfo=None)
    await db.execute(
        InputSource.__table__.update()
        .where(InputSource.id == stuck_id)
        .values(updated_at=now - timedelta(minutes=settings.journal_extraction_stuck_minutes + 5))
    )
    # The database stamps the real clock; state the fresh entry's stamp on the test's clock.
    await db.execute(
        InputSource.__table__.update().where(InputSource.id == fresh_id).values(updated_at=now)
    )
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["recovered"] == 1
    assert [call.args[2].id for call in reader.await_args_list] == [stuck_id]
    assert (await _status(db, stuck_id))[0] == "extracted"
    assert (await _status(db, fresh_id))[0] == "extracting"


@pytest.mark.asyncio
async def test_backlog_isolates_a_failing_entry(db, sample_user):
    bad = await _entry(db, sample_user.id, "Boom.", entry_date=TODAY)
    good = await _entry(db, sample_user.id, "Fine.", entry_date=TODAY - timedelta(days=1))
    await db.commit()
    bad_id, good_id = bad.id, good.id

    async def flaky(session, user_id, entry, targets, **kwargs):
        if entry.id == bad_id:
            raise RuntimeError("model outage")
        return JournalReadResult(made_call=True)

    with patch(READ, AsyncMock(side_effect=flaky)):
        summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["entries"] == 1
    assert (await _status(db, bad_id))[0] == "failed"  # retried next pass
    assert (await _status(db, good_id))[0] == "extracted"


@pytest.mark.asyncio
async def test_backlog_marks_an_empty_entry_read_without_a_call(db, sample_user):
    empty = await _entry(db, sample_user.id, "  \n", entry_date=TODAY)
    await db.commit()

    reader = _reader()
    with patch(READ, reader):
        await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    reader.assert_not_awaited()
    assert (await _status(db, empty.id))[0] == "extracted"


@pytest.mark.asyncio
async def test_a_backlog_read_that_fails_part_way_commits_only_the_failed_marker(
    db, sample_user, monkeypatch
):
    """The failure commit keeps ``failed`` but none of the read's partial writes."""
    from app.ai.llm import ChatChunk, ToolCall
    from app.domains.tasks.models import Task

    class FailsAfterOneWrite:
        calls = 0

        async def stream_chat(self, messages, system_prompt=None, tools=None):
            FailsAfterOneWrite.calls += 1
            if FailsAfterOneWrite.calls > 1:
                raise RuntimeError("model outage mid-read")
            yield ChatChunk(
                tool_call=ToolCall(
                    id="c1",
                    name="tasks__create",
                    arguments={"title": "Dentist", "journal_source_line": "Book the dentist."},
                )
            )

    entry = await _entry(db, sample_user.id, "Book the dentist.", entry_date=TODAY)
    await db.commit()
    entry_id = entry.id
    monkeypatch.setattr("app.ai.assistant.get_assistant_llm", FailsAfterOneWrite)

    summary = await extract_journal_backlog_for_user(db, sample_user.id, today=TODAY)

    assert summary["entries"] == 0
    assert (await _status(db, entry_id))[0] == "failed"
    assert list((await db.scalars(select(Task).where(Task.user_id == sample_user.id))).all()) == []
