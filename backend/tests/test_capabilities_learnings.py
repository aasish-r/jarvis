"""Capability tests for the learnings domain.

The domain shipped with a page, journal extraction and evidence tracking but no
Assistant Capability, so a production request to "save it as a learning" became
a note in a list named "Learning" (2026-10-27). These tests pin the missing
surface: a write that creates a real `Learning`, a read that can recall existing
ones, the archive undo, and the live turn seam (the create tool is in the core
and a turn records its undo).
"""

from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.learnings import (
    ArchiveLearningInput,
    CreateLearningInput,
    ListLearningsInput,
)
from app.ai.llm import ChatChunk, ToolCall
from app.core.models import User
from app.domains.assistant_actions.models import AssistantAction
from app.domains.learnings import service as learnings_service
from app.domains.learnings.models import Learning

LEARNINGS_CAPABILITIES = (
    "learnings.list",
    "learnings.create",
    "learnings.archive",
)


def _context(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _apply_undo(db, user, result):
    registry = build_default_registry()
    undo = registry.get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, user), params)


def test_every_learnings_capability_is_registered_with_the_right_scope():
    registry = build_default_registry()

    for name in LEARNINGS_CAPABILITIES:
        assert registry.get(name) is not None, name

    assert registry.get("learnings.list").permission_scope is PermissionScope.read
    assert registry.get("learnings.create").permission_scope is PermissionScope.write
    assert registry.get("learnings.archive").permission_scope is PermissionScope.write


async def test_create_saves_a_real_learning_and_undo_archives_it(db, sample_user):
    capability = build_default_registry().get("learnings.create")

    result = await capability.run(
        _context(db, sample_user),
        CreateLearningInput(
            title="Distribution is the hard part",
            lesson="Distribution is the hard part, so build it alongside the product.",
            tags=["distribution", "product"],
        ),
    )

    learning = (
        (await db.execute(select(Learning).where(Learning.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert learning.title == "Distribution is the hard part"
    assert learning.lesson.startswith("Distribution is the hard part")
    assert learning.tags == ["distribution", "product"]
    assert learning.status == "active"
    assert result.output["learning_id"] == learning.id
    assert result.undo.capability == "learnings.archive"
    assert result.undo.params == {"learning_id": learning.id}

    await _apply_undo(db, sample_user, result)

    await db.refresh(learning)
    assert learning.status == "archived"


async def test_create_trims_required_text_and_dedupes_tags(db, sample_user):
    capability = build_default_registry().get("learnings.create")

    result = await capability.run(
        _context(db, sample_user),
        CreateLearningInput(
            title="  Start small  ",
            lesson="  A ten minute start still moves the day.  ",
            tags=[" Focus ", "focus", "", "Focus"],
        ),
    )

    assert result.output["title"] == "Start small"
    assert result.output["lesson"] == "A ten minute start still moves the day."
    assert result.output["tags"] == ["Focus"]


def test_create_rejects_a_blank_title_or_lesson():
    with pytest.raises(ValidationError):
        CreateLearningInput(title="   ", lesson="The lesson")
    with pytest.raises(ValidationError):
        CreateLearningInput(title="The title", lesson="   ")


async def test_list_returns_only_this_users_learnings_with_evidence_counts(db, sample_user):
    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    own = await learnings_service.create_learning(
        db, sample_user.id, {"title": "Mine", "lesson": "Mine", "tags": ["focus"]}
    )
    await learnings_service.create_learning(db, other.id, {"title": "Theirs", "lesson": "Theirs"})
    await learnings_service.create_evidence(
        db,
        sample_user.id,
        own.id,
        {
            "occurred_on": date(2026, 10, 27),
            "polarity": "followed",
            "summary": "Used the lesson today.",
        },
    )

    capability = build_default_registry().get("learnings.list")
    result = await capability.run(_context(db, sample_user), ListLearningsInput())

    assert result.output["total"] == 1
    assert [item["title"] for item in result.output["learnings"]] == ["Mine"]
    assert result.output["learnings"][0]["evidence_counts"] == {
        "followed": 1,
        "drifted": 0,
        "noticed": 0,
    }


async def test_list_can_include_archived_learnings(db, sample_user):
    active = await learnings_service.create_learning(
        db, sample_user.id, {"title": "Active", "lesson": "Active"}
    )
    archived = await learnings_service.create_learning(
        db, sample_user.id, {"title": "Archived", "lesson": "Archived"}
    )
    await learnings_service.archive_learning(db, archived)

    capability = build_default_registry().get("learnings.list")
    defaults = await capability.run(_context(db, sample_user), ListLearningsInput())
    everything = await capability.run(_context(db, sample_user), ListLearningsInput(status="all"))

    assert [item["id"] for item in defaults.output["learnings"]] == [active.id]
    assert {item["id"] for item in everything.output["learnings"]} == {active.id, archived.id}
    assert {item["id"]: item["status"] for item in everything.output["learnings"]} == {
        active.id: "active",
        archived.id: "archived",
    }


async def test_archive_hides_a_learning_from_the_active_list(db, sample_user):
    learning = await learnings_service.create_learning(
        db, sample_user.id, {"title": "Archive me", "lesson": "Archive me"}
    )
    capability = build_default_registry().get("learnings.archive")

    result = await capability.run(
        _context(db, sample_user), ArchiveLearningInput(learning_id=learning.id)
    )

    await db.refresh(learning)
    assert result.output["status"] == "archived"
    assert learning.status == "archived"


async def test_archive_rejects_an_unknown_learning(db, sample_user):
    capability = build_default_registry().get("learnings.archive")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(_context(db, sample_user), ArchiveLearningInput(learning_id="missing"))


class _ToolCallingLLM:
    """Scripted model: calls one tool, then answers."""

    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.tools_seen: list[list[str]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.tools_seen.append([tool["function"]["name"] for tool in tools or []])
        if len(self.tools_seen) == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="Saved the learning.")


@pytest.mark.asyncio
async def test_a_turn_saves_a_learning_through_the_core_and_records_undo(db, sample_user):
    llm = _ToolCallingLLM(
        "learnings__create",
        {
            "title": "Distribution is the hard part",
            "lesson": "Build distribution alongside the product.",
            "tags": ["distribution"],
        },
    )

    events = [
        event
        async for event in stream_turn(
            db,
            sample_user.id,
            "save it as a learning",
            llm,
            build_default_registry(),
        )
    ]

    assert events[-1].type == "done"
    # The save tool is always on: no discovery step is needed to save a lesson.
    assert "learnings__create" in llm.tools_seen[0]

    learning = (
        (await db.execute(select(Learning).where(Learning.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert learning.title == "Distribution is the hard part"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "learnings.create"
    assert action.undo_capability_name == "learnings.archive"
    assert action.undo_params == {"learning_id": learning.id}
    assert action.status == "applied"
