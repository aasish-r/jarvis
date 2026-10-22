"""Journal mining (#181): deterministic classification, dedupe and batching.

Ruling 9: the journal is a first-class capture source, but it is the only source
that needs a filter. Mining never creates a task silently — both explicit and
ambiguous intentions become at most one ``coaching_candidate`` per entry, and an
approval is what turns it into a task. These tests pin that split, the
one-candidate rule, the content-hash marker, and the batch pass's consent gate
and per-entry error isolation.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.models import InputSource
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions import journal_mining
from app.domains.suggestions.mining_models import JournalMineMarker
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

TODAY = date(2026, 10, 19)  # Monday


async def _entry(
    db,
    user_id: str,
    text: str,
    *,
    entry_date: date = TODAY,
    status: str = "extracted",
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


async def _tasks(db, user_id: str) -> list[Task]:
    result = await db.execute(select(Task).where(Task.user_id == user_id))
    return list(result.scalars().all())


async def _candidates(db, user_id: str) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.type == coaching_suggestions.COACHING_CANDIDATE,
        )
    )
    return list(result.scalars().all())


async def _marker(db, user_id: str, entry_id: str) -> JournalMineMarker | None:
    result = await db.execute(
        select(JournalMineMarker).where(
            JournalMineMarker.user_id == user_id,
            JournalMineMarker.input_source_id == entry_id,
        )
    )
    return result.scalars().first()


@pytest.mark.asyncio
async def test_explicit_sentence_becomes_one_candidate_not_a_task(db, sample_user):
    quote = "I'll run tomorrow."
    entry = await _entry(db, sample_user.id, f"A long day. {quote}")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "candidate"
    assert outcome.quote == quote
    assert outcome.candidate is not None
    assert await _tasks(db, sample_user.id) == []
    candidates = await _candidates(db, sample_user.id)
    assert len(candidates) == 1
    assert candidates[0].body_text == coaching_suggestions.candidate_body(quote)
    assert candidates[0].input_source_id == entry.id
    parsed = candidates[0].parsed_data
    assert parsed["quote"] == quote
    assert parsed["what"] == "run tomorrow"
    assert parsed["due_at"] == (TODAY + timedelta(days=1)).isoformat()
    assert parsed["source_date"] == TODAY.isoformat()
    assert parsed["signal_kind"] == "journal_candidate"
    assert (await _marker(db, sample_user.id, entry.id)) is not None


@pytest.mark.asyncio
async def test_an_undated_intention_keeps_its_due_at_empty(db, sample_user):
    entry = await _entry(db, sample_user.id, "I'll call the dentist.")

    await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    candidate = (await _candidates(db, sample_user.id))[0]
    assert candidate.parsed_data["due_at"] is None
    assert await _tasks(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_ambiguous_intention_becomes_one_candidate(db, sample_user):
    quote = "I should probably get back into running"
    entry = await _entry(db, sample_user.id, quote)

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "candidate"
    assert outcome.quote == quote
    assert await _tasks(db, sample_user.id) == []
    candidates = await _candidates(db, sample_user.id)
    assert len(candidates) == 1
    assert candidates[0].body_text == coaching_suggestions.candidate_body(quote)
    assert candidates[0].input_source_id == entry.id
    assert candidates[0].parsed_data["what"] == "get back into running"


@pytest.mark.asyncio
async def test_every_hedge_phrasing_is_recognised(db, sample_user):
    for text in (
        "I want to start yoga.",
        "Maybe I’ll run on Saturday.",
        "I’ve been meaning to call the dentist.",
    ):
        assert journal_mining.ambiguous_sentence(text) is not None


@pytest.mark.asyncio
async def test_an_explicit_intention_outranks_an_earlier_hedge(db, sample_user):
    entry = await _entry(db, sample_user.id, "I should run more. I'll run Tuesday and Thursday.")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "candidate"
    assert outcome.quote == "I'll run Tuesday and Thursday."
    candidates = await _candidates(db, sample_user.id)
    assert len(candidates) == 1
    assert candidates[0].parsed_data["what"] == "run Tuesday and Thursday"
    assert candidates[0].parsed_data["quote"] == "I'll run Tuesday and Thursday."


@pytest.mark.asyncio
async def test_reflection_only_entry_creates_nothing(db, sample_user):
    entry = await _entry(db, sample_user.id, "This week was brutal. Work ran late every night.")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "reflection"
    assert outcome.processed is True
    assert await _candidates(db, sample_user.id) == []
    assert await _tasks(db, sample_user.id) == []
    marker = await _marker(db, sample_user.id, entry.id)
    assert marker is not None


@pytest.mark.asyncio
async def test_one_candidate_at_most_per_entry(db, sample_user):
    entry = await _entry(
        db,
        sample_user.id,
        "I should run more. I want to eat better. Maybe I'll read at night.",
    )

    await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    candidates = await _candidates(db, sample_user.id)
    assert len(candidates) == 1
    assert candidates[0].parsed_data["quote"] == "I should run more."


@pytest.mark.asyncio
async def test_unchanged_text_is_never_mined_twice(db, sample_user):
    entry = await _entry(db, sample_user.id, "I'll run tomorrow.")
    first = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)
    marker_before = await _marker(db, sample_user.id, entry.id)
    mined_before = marker_before.mined_at

    second = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert first.processed is True
    assert second.kind == "unchanged"
    assert second.processed is False
    assert len(await _candidates(db, sample_user.id)) == 1
    assert (await _marker(db, sample_user.id, entry.id)).mined_at == mined_before


@pytest.mark.asyncio
async def test_edited_text_re_mines_and_updates_the_marker(db, sample_user):
    entry = await _entry(db, sample_user.id, "I should run more.")
    await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)
    old_hash = (await _marker(db, sample_user.id, entry.id)).content_hash

    entry.content = "I'll run Thursday."
    entry.extraction_status = "stale"
    await db.flush()

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "candidate"
    marker = await _marker(db, sample_user.id, entry.id)
    assert marker.content_hash == journal_mining.content_hash("I'll run Thursday.")
    assert marker.content_hash != old_hash
    quotes = [candidate.parsed_data["quote"] for candidate in await _candidates(db, sample_user.id)]
    assert "I'll run Thursday." in quotes
    assert await _tasks(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_batch_mines_changed_entries_and_isolates_per_entry_errors(
    db, sample_user, monkeypatch
):
    good = await _entry(db, sample_user.id, "I'll run tomorrow.", entry_date=date(2026, 10, 18))
    bad = await _entry(db, sample_user.id, "explode", entry_date=date(2026, 10, 19))
    real_mine = journal_mining.mine_entry

    async def flaky(db_session, user_id, entry, *, today=None):
        if entry.id == bad.id:
            raise RuntimeError("boom")
        return await real_mine(db_session, user_id, entry, today=today)

    monkeypatch.setattr(journal_mining, "mine_entry", flaky)

    mined = await journal_mining.mine_pending_journals(db)

    assert mined == 1
    candidates = await _candidates(db, sample_user.id)
    assert [row.input_source_id for row in candidates] == [good.id]
    assert (await _marker(db, sample_user.id, good.id)) is not None
    assert (await _marker(db, sample_user.id, bad.id)) is None


@pytest.mark.asyncio
async def test_batch_respects_the_journal_consent_family(db, sample_user):
    from app.domains.settings.service import get_or_create

    entry = await _entry(db, sample_user.id, "I'll run tomorrow.")
    settings = await get_or_create(db, sample_user.id)
    settings.coach_sources = {**settings.coach_sources, "journal": False}
    await db.flush()

    mined = await journal_mining.mine_pending_journals(db)

    assert mined == 0
    assert await _candidates(db, sample_user.id) == []
    assert (await _marker(db, sample_user.id, entry.id)) is None


@pytest.mark.asyncio
async def test_batch_skips_entries_mid_extraction(db, sample_user):
    await _entry(db, sample_user.id, "I'll run tomorrow.", status="extracting")

    assert await journal_mining.mine_pending_journals(db) == 0
