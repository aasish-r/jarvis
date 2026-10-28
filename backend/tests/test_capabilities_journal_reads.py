"""Capability tests for the Journal and reflection reads (T2/#301).

The Assistant could append to the Journal but could not read the user's own
words or the reflections the product generates. These tests pin the five read
Capabilities: they answer real questions from stored rows, default to the
user-local clock (``CapabilityContext.today``, never the server clock), are
owner-scoped, and never trigger extraction or generation on a read.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.journal import JournalReadInput, JournalSearchInput
from app.ai.llm import ChatChunk, ToolCall
from app.core.time import today as user_today
from app.domains.daily_reflections.models import DailyReflection
from app.domains.journal import service as journal_service
from app.domains.monthly_reflections.models import MonthlyReflection
from app.domains.weekly_summaries.models import WeeklySummary

READ_CAPABILITIES = (
    "journal.read",
    "journal.search",
    "reflections.daily",
    "reflections.weekly",
    "reflections.monthly",
)


def _context(db, user, today: date | None = None) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=today or date.today())


async def _run(db, user, name: str, payload: dict, *, today: date | None = None):
    capability = build_default_registry().get(name)
    assert capability is not None
    params = capability.input_schema.model_validate(payload)
    return await capability.run(_context(db, user, today=today), params)


async def _other_user(db):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    return other


# --- registration -----------------------------------------------------------


def test_the_five_reads_are_registered_as_visible_reads():
    registry = build_default_registry()

    for name in READ_CAPABILITIES:
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.read, name
        assert capability.hidden is False, name


async def test_the_reads_emit_no_view_components(db, sample_user):
    # #301 is backend-only: prose output, no new View Component.
    await journal_service.upsert_entry(db, sample_user.id, date.today(), "A quiet day.")
    names = {
        "journal.read": {"date": date.today().isoformat()},
        "journal.search": {"query": "quiet"},
        "reflections.daily": {},
        "reflections.weekly": {},
        "reflections.monthly": {},
    }

    for name, payload in names.items():
        result = await _run(db, sample_user, name, payload)
        assert result.views == [], name
        assert result.undo is None, name


# --- journal.read -----------------------------------------------------------


async def test_journal_read_returns_a_single_local_date(db, sample_user):
    yesterday = await user_today(db, sample_user.id)
    yesterday -= timedelta(days=1)
    await journal_service.upsert_entry(db, sample_user.id, yesterday, "Shipped the journal read.")

    result = await _run(db, sample_user, "journal.read", {"date": yesterday.isoformat()})

    assert result.output["found"] is True
    assert result.output["entries"] == [
        {
            "date": yesterday.isoformat(),
            "content": "Shipped the journal read.",
            "extraction_status": "pending",
        }
    ]
    assert "Shipped the journal read." in result.output["text"]
    assert yesterday.isoformat() in result.output["text"]


async def test_journal_read_defaults_to_the_context_today(db, sample_user):
    pinned = date(2026, 5, 4)
    await journal_service.upsert_entry(db, sample_user.id, pinned, "Pinned day.")

    result = await _run(db, sample_user, "journal.read", {}, today=pinned)

    assert result.output["found"] is True
    assert [entry["date"] for entry in result.output["entries"]] == [pinned.isoformat()]


async def test_journal_read_returns_a_window_in_chronological_order(db, sample_user):
    start = date(2026, 5, 4)
    for offset, text in enumerate(("Monday.", "Tuesday.", "Wednesday.")):
        await journal_service.upsert_entry(db, sample_user.id, start + timedelta(days=offset), text)
    # Outside the window: never returned.
    await journal_service.upsert_entry(db, sample_user.id, start - timedelta(days=1), "Before.")
    await journal_service.upsert_entry(db, sample_user.id, start + timedelta(days=4), "After.")

    result = await _run(
        db,
        sample_user,
        "journal.read",
        {
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=2)).isoformat(),
        },
    )

    assert [entry["content"] for entry in result.output["entries"]] == [
        "Monday.",
        "Tuesday.",
        "Wednesday.",
    ]
    assert result.output["from_date"] == start.isoformat()
    assert result.output["to_date"] == (start + timedelta(days=2)).isoformat()


def test_journal_read_accepts_31_days_and_rejects_more():
    start = date(2026, 5, 1)
    JournalReadInput.model_validate(
        {"start_date": start.isoformat(), "end_date": (start + timedelta(days=30)).isoformat()}
    )
    with pytest.raises(ValidationError):
        JournalReadInput.model_validate(
            {"start_date": start.isoformat(), "end_date": (start + timedelta(days=31)).isoformat()}
        )
    with pytest.raises(ValidationError):
        JournalReadInput.model_validate({"start_date": start.isoformat()})


async def test_journal_read_is_honest_when_nothing_was_written(db, sample_user):
    result = await _run(db, sample_user, "journal.read", {"date": date(2026, 5, 4).isoformat()})

    assert result.output["found"] is False
    assert result.output["entries"] == []
    assert "Nothing written" in result.output["text"]


async def test_journal_read_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    day = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, other.id, day, "The other user's secret.")

    result = await _run(db, sample_user, "journal.read", {"date": day.isoformat()})

    assert result.output["found"] is False
    assert "secret" not in result.output["text"]


# --- journal.search ---------------------------------------------------------


async def test_journal_search_is_a_case_insensitive_substring_newest_first(db, sample_user):
    today = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(
        db, sample_user.id, today - timedelta(days=2), "An unrelated errand."
    )
    await journal_service.upsert_entry(
        db, sample_user.id, today - timedelta(days=1), "Project Kickoff went well."
    )
    await journal_service.upsert_entry(db, sample_user.id, today, "Shipped the PROJECT read today.")

    result = await _run(db, sample_user, "journal.search", {"query": "project"})

    assert result.output["count"] == 2
    assert [match["date"] for match in result.output["matches"]] == [
        today.isoformat(),
        (today - timedelta(days=1)).isoformat(),
    ]
    assert "PROJECT" in result.output["matches"][0]["snippet"]
    assert "nothing" not in result.output["text"].lower()


async def test_journal_search_returns_a_snippet_not_the_whole_entry(db, sample_user):
    today = await user_today(db, sample_user.id)
    long_entry = "x" * 400 + " the needle " + "y" * 400
    await journal_service.upsert_entry(db, sample_user.id, today, long_entry)

    result = await _run(db, sample_user, "journal.search", {"query": "needle"})

    snippet = result.output["matches"][0]["snippet"]
    assert "needle" in snippet.lower()
    assert len(snippet) < len(long_entry)


async def test_journal_search_limit_is_capped_at_twenty():
    JournalSearchInput.model_validate({"query": "x", "limit": 20})
    with pytest.raises(ValidationError):
        JournalSearchInput.model_validate({"query": "x", "limit": 21})
    with pytest.raises(ValidationError):
        JournalSearchInput.model_validate({"query": "   "})


async def test_journal_search_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    day = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, other.id, day, "Other user's private project note.")

    result = await _run(db, sample_user, "journal.search", {"query": "project"})

    assert result.output["count"] == 0
    assert "private" not in result.output["text"]


async def test_journal_search_returns_an_honest_empty_result(db, sample_user):
    await journal_service.upsert_entry(
        db, sample_user.id, await user_today(db, sample_user.id), "A quiet day."
    )

    result = await _run(db, sample_user, "journal.search", {"query": "zebra"})

    assert result.output["count"] == 0
    assert result.output["matches"] == []
    assert "zebra" in result.output["text"]
    assert "No journal entries" in result.output["text"]


# --- reflections.daily ------------------------------------------------------


def _daily(user_id: str, day: date, narrative: str) -> DailyReflection:
    return DailyReflection(
        user_id=user_id,
        date=day,
        narrative=narrative,
        reflection_question="What would help tomorrow?",
        push_level_used=2,
        digest_items=[],
    )


async def test_daily_reflection_reads_the_stored_row(db, sample_user):
    day = await user_today(db, sample_user.id)
    db.add(_daily(sample_user.id, day, "You slept badly but shipped the read."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.daily", {"date": day.isoformat()})

    assert result.output["generated"] is True
    assert result.output["date"] == day.isoformat()
    assert result.output["narrative"] == "You slept badly but shipped the read."
    assert result.output["reflection_question"] == "What would help tomorrow?"
    assert "You slept badly but shipped the read." in result.output["text"]


async def test_daily_reflection_defaults_to_today_then_latest(db, sample_user):
    yesterday = (await user_today(db, sample_user.id)) - timedelta(days=1)
    db.add(_daily(sample_user.id, yesterday, "Yesterday's stored reflection."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.daily", {})

    assert result.output["generated"] is True
    assert result.output["date"] == yesterday.isoformat()
    assert result.output["narrative"] == "Yesterday's stored reflection."


async def test_daily_reflection_is_honest_when_nothing_was_generated(db, sample_user):
    result = await _run(db, sample_user, "reflections.daily", {})

    assert result.output["generated"] is False
    assert result.output["narrative"] is None
    assert "Nothing generated" in result.output["text"]


async def test_daily_reflection_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    day = await user_today(db, sample_user.id)
    db.add(_daily(other.id, day, "The other user's reflection."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.daily", {"date": day.isoformat()})

    assert result.output["generated"] is False
    assert "other user" not in result.output["text"]


# --- reflections.weekly -----------------------------------------------------


def _weekly(user_id: str, week_start: date, narrative: str) -> WeeklySummary:
    return WeeklySummary(
        user_id=user_id,
        week_start=week_start,
        narrative=narrative,
        patterns=["Mornings were the reliable window."],
        wins=["Shipped the weekly read."],
        reflection_question="What would make next week lighter?",
        push_level_used=2,
    )


async def test_weekly_reflection_reads_a_monday_anchored_week(db, sample_user):
    day = await user_today(db, sample_user.id)
    monday = day - timedelta(days=day.weekday())
    db.add(_weekly(sample_user.id, monday, "A steady week with one clear win."))
    await db.flush()

    # A mid-week date resolves to the same Monday-anchored week.
    result = await _run(
        db,
        sample_user,
        "reflections.weekly",
        {"week_start": (monday + timedelta(days=2)).isoformat()},
    )

    assert result.output["generated"] is True
    assert result.output["week_start"] == monday.isoformat()
    assert result.output["week_end"] == (monday + timedelta(days=6)).isoformat()
    assert result.output["narrative"] == "A steady week with one clear win."
    assert result.output["patterns"] == ["Mornings were the reliable window."]
    assert result.output["wins"] == ["Shipped the weekly read."]
    assert "A steady week with one clear win." in result.output["text"]


async def test_weekly_reflection_defaults_to_the_current_week_then_latest(db, sample_user):
    day = await user_today(db, sample_user.id)
    this_monday = day - timedelta(days=day.weekday())
    last_monday = this_monday - timedelta(days=7)
    db.add(_weekly(sample_user.id, last_monday, "Last week's stored summary."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.weekly", {})

    assert result.output["generated"] is True
    assert result.output["week_start"] == last_monday.isoformat()
    assert result.output["narrative"] == "Last week's stored summary."


async def test_weekly_reflection_is_honest_for_an_explicit_empty_week(db, sample_user):
    day = await user_today(db, sample_user.id)
    this_monday = day - timedelta(days=day.weekday())
    db.add(_weekly(sample_user.id, this_monday - timedelta(days=7), "Last week only."))
    await db.flush()
    empty_week = this_monday + timedelta(days=7)

    result = await _run(
        db, sample_user, "reflections.weekly", {"week_start": empty_week.isoformat()}
    )

    assert result.output["generated"] is False
    assert result.output["narrative"] is None
    assert "Nothing generated" in result.output["text"]


async def test_weekly_reflection_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    day = await user_today(db, sample_user.id)
    monday = day - timedelta(days=day.weekday())
    db.add(_weekly(other.id, monday, "The other user's weekly summary."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.weekly", {"week_start": monday.isoformat()})

    assert result.output["generated"] is False
    assert "other user" not in result.output["text"]


# --- reflections.monthly ----------------------------------------------------


def _monthly(user_id: str, month_start: date, narrative: str) -> MonthlyReflection:
    return MonthlyReflection(
        user_id=user_id,
        month_start=month_start,
        narrative=narrative,
        reflection_question="What will matter next month?",
        push_level_used=2,
    )


async def test_monthly_reflection_reads_a_local_month(db, sample_user):
    day = await user_today(db, sample_user.id)
    month_start = date(day.year, day.month, 1)
    db.add(_monthly(sample_user.id, month_start, "A month of steady progress."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.monthly", {"month_start": day.isoformat()})

    assert result.output["generated"] is True
    assert result.output["month_start"] == month_start.isoformat()
    assert result.output["narrative"] == "A month of steady progress."
    assert "A month of steady progress." in result.output["text"]


async def test_monthly_reflection_defaults_to_the_current_month_then_latest(db, sample_user):
    day = await user_today(db, sample_user.id)
    previous_month = (date(day.year, day.month, 1) - timedelta(days=1)).replace(day=1)
    db.add(_monthly(sample_user.id, previous_month, "Last month's stored reflection."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.monthly", {})

    assert result.output["generated"] is True
    assert result.output["month_start"] == previous_month.isoformat()
    assert result.output["narrative"] == "Last month's stored reflection."


async def test_monthly_reflection_is_honest_for_an_explicit_empty_month(db, sample_user):
    result = await _run(db, sample_user, "reflections.monthly", {"month_start": "2026-01-15"})

    assert result.output["generated"] is False
    assert result.output["narrative"] is None
    assert "Nothing generated" in result.output["text"]


async def test_monthly_reflection_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    db.add(_monthly(other.id, date(2026, 1, 1), "The other user's monthly reflection."))
    await db.flush()

    result = await _run(db, sample_user, "reflections.monthly", {"month_start": "2026-01-01"})

    assert result.output["generated"] is False
    assert "other user" not in result.output["text"]


# --- read-only proof --------------------------------------------------------


async def test_reads_never_trigger_extraction_or_generation(db, sample_user, monkeypatch):
    """Every read path is a pure query: the write/generation seams are booby-trapped."""
    from app.domains.daily_reflections import service as daily_service
    from app.domains.monthly_reflections import service as monthly_service
    from app.domains.weekly_summaries import service as weekly_service

    def boom(*args, **kwargs):
        raise AssertionError("a read triggered a write/generation seam")

    for module, name in (
        (journal_service, "_schedule_extraction_if_needed"),
        (journal_service, "trigger_extraction"),
        (journal_service, "rebuild_extraction"),
        (journal_service, "append_entry"),
        (journal_service, "upsert_entry"),
        (daily_service, "generate_if_missing"),
        (weekly_service, "generate"),
        (weekly_service, "generate_if_missing"),
        (monthly_service, "generate_if_missing"),
    ):
        monkeypatch.setattr(module, name, boom)

    day = await user_today(db, sample_user.id)
    monday = day - timedelta(days=day.weekday())
    db.add(_daily(sample_user.id, day, "Daily."))
    db.add(_weekly(sample_user.id, monday, "Weekly."))
    db.add(_monthly(sample_user.id, date(day.year, day.month, 1), "Monthly."))
    db.add(
        journal_service.InputSource(
            user_id=sample_user.id, type="journal", date=day, content="Stored journal text."
        )
    )
    await db.flush()

    results = [
        await _run(db, sample_user, "journal.read", {"date": day.isoformat()}),
        await _run(db, sample_user, "journal.search", {"query": "stored"}),
        await _run(db, sample_user, "reflections.daily", {"date": day.isoformat()}),
        await _run(db, sample_user, "reflections.weekly", {"week_start": monday.isoformat()}),
        await _run(
            db,
            sample_user,
            "reflections.monthly",
            {"month_start": date(day.year, day.month, 1).isoformat()},
        ),
    ]

    assert all(result.output["text"] for result in results)


async def test_reads_do_not_write_audit_actions_or_effects(db, sample_user):
    from sqlalchemy import func, select

    from app.domains.assistant_actions.models import AssistantAction
    from app.domains.audit.models import AiAuditLog

    day = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, sample_user.id, day, "Stored journal text.")
    before_calls = (await db.execute(select(func.count()).select_from(AiAuditLog))).scalar_one()

    await _run(db, sample_user, "journal.read", {"date": day.isoformat()})
    await _run(db, sample_user, "journal.search", {"query": "stored"})

    after_calls = (await db.execute(select(func.count()).select_from(AiAuditLog))).scalar_one()
    assert after_calls == before_calls
    actions = (await db.execute(select(func.count()).select_from(AssistantAction))).scalar_one()
    assert actions == 0
    entry = await journal_service.get_entry(db, sample_user.id, day)
    assert entry is not None
    assert entry.extraction_status == "pending"


# --- live turn (scripted) ---------------------------------------------------


class _ToolCallingLLM:
    """Scripted model: calls one tool, then answers; records the tool results."""

    def __init__(self, tool_name: str, arguments: dict, answer: str = "Here is what I found."):
        self.tool_name = tool_name
        self.arguments = arguments
        self.answer = answer
        self.tool_result_contents: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        for message in messages:
            if message.get("role") == "tool":
                self.tool_result_contents.append(message.get("content") or "")
        if not self.tool_result_contents:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text=self.answer)


async def _scripted_turn(db, user, tool_name, arguments, answer="Here is what I found."):
    llm = _ToolCallingLLM(tool_name, arguments, answer)
    events = [
        event async for event in stream_turn(db, user.id, answer, llm, build_default_registry())
    ]
    assert events[-1].type == "done"
    assert llm.tool_result_contents, "the scripted turn did not receive a tool result"
    return "\n".join(llm.tool_result_contents)


async def test_turn_answers_what_did_i_write_yesterday(db, sample_user):
    today = await user_today(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await journal_service.upsert_entry(
        db, sample_user.id, yesterday, "Slept badly, shipped the read."
    )

    tool_result = await _scripted_turn(
        db, sample_user, "journal__read", {"date": yesterday.isoformat()}
    )

    assert "Slept badly, shipped the read." in tool_result
    assert yesterday.isoformat() in tool_result


async def test_turn_answers_summarise_last_weeks_reflection(db, sample_user):
    today = await user_today(db, sample_user.id)
    this_monday = today - timedelta(days=today.weekday())
    last_monday = this_monday - timedelta(days=7)
    db.add(_weekly(sample_user.id, last_monday, "Last week I kept the mornings clean."))
    await db.flush()

    tool_result = await _scripted_turn(
        db, sample_user, "reflections__weekly", {"week_start": last_monday.isoformat()}
    )

    assert "Last week I kept the mornings clean." in tool_result
    assert last_monday.isoformat() in tool_result


async def test_turn_answers_show_me_my_monthly_reflection(db, sample_user):
    today = await user_today(db, sample_user.id)
    month_start = date(today.year, today.month, 1)
    db.add(_monthly(sample_user.id, month_start, "This month I learned to pace the work."))
    await db.flush()

    tool_result = await _scripted_turn(
        db, sample_user, "reflections__monthly", {"month_start": month_start.isoformat()}
    )

    assert "This month I learned to pace the work." in tool_result


async def test_turn_never_returns_another_users_journal_entry(db, sample_user):
    other = await _other_user(db)
    today = await user_today(db, sample_user.id)
    await journal_service.upsert_entry(db, other.id, today, "The other user's secret.")

    tool_result = await _scripted_turn(
        db, sample_user, "journal__read", {"date": today.isoformat()}
    )

    assert "secret" not in tool_result
    assert "Nothing written" in tool_result
