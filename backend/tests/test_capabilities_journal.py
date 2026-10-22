"""Capability tests for the journal domain."""

from datetime import date, timedelta

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.journal import AppendJournalInput
from app.ai.capabilities.routing import CapabilityRouter
from app.domains.journal import service as journal_service


def _context(db, user, today=None):
    return CapabilityContext(db=db, user_id=user.id, today=today or date.today())


def test_journal_append_capability_is_registered_as_a_write_with_a_tool_definition():
    registry = build_default_registry()
    capability = registry.get("journal.append")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.write
    assert capability.namespace == "journal"
    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "journal__append" in tool_names


async def test_append_creates_todays_entry(db, sample_user):
    capability = build_default_registry().get("journal.append")

    result = await capability.run(
        _context(db, sample_user),
        AppendJournalInput(text="Slept badly, but shipped the ticket."),
    )

    assert result.output["created"] is True
    assert result.output["date"] == date.today().isoformat()
    assert result.output["appended_text"] == "Slept badly, but shipped the ticket."
    assert result.output["entry_length"] == len("Slept badly, but shipped the ticket.")
    assert result.output["input_source_id"]
    entry = await journal_service.get_entry(db, sample_user.id, date.today())
    assert entry is not None
    assert entry.content == "Slept badly, but shipped the ticket."


async def test_append_extends_an_existing_entry_without_overwriting_it(db, sample_user):
    capability = build_default_registry().get("journal.append")
    today = date.today()
    await capability.run(_context(db, sample_user), AppendJournalInput(text="First thought."))

    result = await capability.run(
        _context(db, sample_user), AppendJournalInput(text="Second thought.")
    )

    assert result.output["created"] is False
    assert result.output["appended_text"] == "Second thought."
    assert result.output["entry_length"] == len("First thought.\n\n---\nSecond thought.")
    entry = await journal_service.get_entry(db, sample_user.id, today)
    assert entry.content == "First thought.\n\n---\nSecond thought."


async def test_append_honours_an_explicit_date(db, sample_user):
    capability = build_default_registry().get("journal.append")
    yesterday = date.today() - timedelta(days=1)

    result = await capability.run(
        _context(db, sample_user),
        AppendJournalInput(text="Backfilled.", entry_date=yesterday),
    )

    assert result.output["date"] == yesterday.isoformat()
    assert await journal_service.get_entry(db, sample_user.id, yesterday) is not None
    assert await journal_service.get_entry(db, sample_user.id, date.today()) is None


async def test_append_uses_the_context_date_not_the_server_clock(db, sample_user):
    # The domain's append_entry resolves its own entry by (user, type, date), so
    # the Capability must feed it context.today (P0-B2/#67), never the clock.
    capability = build_default_registry().get("journal.append")
    pinned = date(2026, 1, 2)

    result = await capability.run(
        _context(db, sample_user, today=pinned), AppendJournalInput(text="New year.")
    )

    assert result.output["date"] == pinned.isoformat()
    assert await journal_service.get_entry(db, sample_user.id, pinned) is not None
    assert await journal_service.get_entry(db, sample_user.id, date.today()) is None


async def test_append_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    capability = build_default_registry().get("journal.append")
    await capability.run(_context(db, sample_user), AppendJournalInput(text="Mine."))

    assert await journal_service.get_entry(db, other.id, date.today()) is None


async def test_append_declares_no_undo(db, sample_user):
    capability = build_default_registry().get("journal.append")

    result = await capability.run(_context(db, sample_user), AppendJournalInput(text="No undo."))

    assert result.undo is None


async def test_append_marks_an_extracted_entry_stale(db, sample_user):
    capability = build_default_registry().get("journal.append")
    await capability.run(_context(db, sample_user), AppendJournalInput(text="Original."))
    entry = await journal_service.get_entry(db, sample_user.id, date.today())
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.flush()

    await capability.run(_context(db, sample_user), AppendJournalInput(text="More."))

    refreshed = await journal_service.get_entry(db, sample_user.id, date.today())
    assert refreshed.extraction_status == "stale"


def test_append_rejects_empty_text():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AppendJournalInput(text="")


def test_journal_phrasings_route_to_the_namespace():
    # "reflect on today" contains the planner token "today", so without journal
    # synonyms the namespace match would not include journal and the write tool
    # would be hidden. Curated, journal-specific tokens must keep it reachable.
    router = CapabilityRouter()
    for message in ("reflect on today", "journal this", "write in my diary", "dear diary"):
        decision = router.route(message, build_default_registry())
        exposed = {capability.name for capability in decision.capabilities}
        assert "journal.append" in exposed, message
