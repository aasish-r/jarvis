"""Journal mining (#181): deterministic classification, dedupe and batching.

Ruling 9: the journal is a first-class capture source, but it is the only source
that needs a filter. These tests pin the three-way split, the "at most one
commitment and one candidate per entry" rule, the content-hash marker, and the
batch pass's consent gate and per-entry error isolation.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.core.models import InputSource
from app.domains.coaching.models import Commitment
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions import journal_mining
from app.domains.suggestions.mining_models import JournalMineMarker
from app.domains.suggestions.models import Suggestion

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


async def _commitments(db, user_id: str) -> list[Commitment]:
    result = await db.execute(select(Commitment).where(Commitment.user_id == user_id))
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
async def test_explicit_sentence_becomes_one_journal_commitment(db, sample_user):
    entry = await _entry(db, sample_user.id, "A long day. I'll run tomorrow.")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "commitment"
    assert outcome.quote == "I'll run tomorrow."
    rows = await _commitments(db, sample_user.id)
    assert len(rows) == 1
    commitment = rows[0]
    assert commitment.origin == "journal"
    assert commitment.what == "I'll run tomorrow."
    assert commitment.source_id == entry.id
    assert commitment.source_quote == "I'll run tomorrow."
    assert commitment.source_date == TODAY
    assert commitment.due_at == date(2026, 10, 20)
    assert commitment.check_back_at == date(2026, 10, 21)
    assert commitment.status == "open"


@pytest.mark.asyncio
async def test_a_commitment_with_no_date_checks_back_the_day_after_it_was_written(db, sample_user):
    entry = await _entry(db, sample_user.id, "I'll call the dentist.")

    await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    commitment = (await _commitments(db, sample_user.id))[0]
    assert commitment.due_at is None
    assert commitment.check_back_at == date(2026, 10, 20)


@pytest.mark.asyncio
async def test_ambiguous_intention_becomes_one_candidate_not_a_commitment(db, sample_user):
    quote = "I should probably get back into running"
    entry = await _entry(db, sample_user.id, quote)

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "candidate"
    assert outcome.quote == quote
    assert await _commitments(db, sample_user.id) == []
    candidates = await _candidates(db, sample_user.id)
    assert len(candidates) == 1
    assert candidates[0].body_text == coaching_suggestions.candidate_body(quote)
    assert candidates[0].input_source_id == entry.id
    assert candidates[0].parsed_data["what"] == "get back into running"
    assert candidates[0].parsed_data["source_date"] == TODAY.isoformat()


@pytest.mark.asyncio
async def test_every_hedge_phrasing_is_recognised(db, sample_user):
    for text in (
        "I want to start yoga.",
        "Maybe I’ll run on Saturday.",
        "I’ve been meaning to call the dentist.",
    ):
        assert journal_mining.ambiguous_sentence(text) is not None


@pytest.mark.asyncio
async def test_reflection_only_entry_creates_nothing(db, sample_user):
    entry = await _entry(db, sample_user.id, "This week was brutal. Work ran late every night.")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "reflection"
    assert outcome.processed is True
    assert await _commitments(db, sample_user.id) == []
    assert await _candidates(db, sample_user.id) == []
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
async def test_an_explicit_commitment_wins_over_an_earlier_hedge(db, sample_user):
    entry = await _entry(db, sample_user.id, "I should run more. I'll run Tuesday and Thursday.")

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.kind == "commitment"
    assert await _candidates(db, sample_user.id) == []
    assert len(await _commitments(db, sample_user.id)) == 1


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
    assert len(await _commitments(db, sample_user.id)) == 1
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

    assert outcome.kind == "commitment"
    marker = await _marker(db, sample_user.id, entry.id)
    assert marker.content_hash == journal_mining.content_hash("I'll run Thursday.")
    assert marker.content_hash != old_hash
    commitments = await _commitments(db, sample_user.id)
    assert [row.source_quote for row in commitments] == ["I'll run Thursday."]


@pytest.mark.asyncio
async def test_a_sentence_the_extractor_already_stored_is_not_duplicated(db, sample_user):
    entry = await _entry(db, sample_user.id, "I'll run tomorrow.")
    existing = Commitment(
        user_id=sample_user.id,
        what="I'll run tomorrow.",
        origin="journal",
        source_id=entry.id,
        source_quote="I'll run tomorrow.",
        source_date=TODAY,
        check_back_at=date(2026, 10, 21),
        status="open",
    )
    db.add(existing)
    await db.flush()

    outcome = await journal_mining.mine_entry(db, sample_user.id, entry, today=TODAY)

    assert outcome.commitment is not None
    assert outcome.commitment.id == existing.id
    assert len(await _commitments(db, sample_user.id)) == 1
    assert (await _marker(db, sample_user.id, entry.id)) is not None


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
    commitments = await _commitments(db, sample_user.id)
    assert [row.source_id for row in commitments] == [good.id]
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
    assert await _commitments(db, sample_user.id) == []
    assert (await _marker(db, sample_user.id, entry.id)) is None


@pytest.mark.asyncio
async def test_batch_skips_entries_mid_extraction(db, sample_user):
    await _entry(db, sample_user.id, "I'll run tomorrow.", status="extracting")

    assert await journal_mining.mine_pending_journals(db) == 0
