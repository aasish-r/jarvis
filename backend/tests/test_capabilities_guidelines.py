"""Seam 2: the guideline Capabilities.

Each Capability's `run` is exercised against the real test database, asserting
the domain effect, the View Reference it surfaces, and that its UndoSpec is
executable. The underlying service already has its own suite under
`tests/domains/test_generic_guidelines.py`.
"""

import pytest

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    ModelTier,
    PermissionScope,
)
from app.ai.capabilities.guidelines import (
    ArchiveGuidelineInput,
    CreateGuidelineInput,
    ListGuidelinesInput,
    UpdateGuidelineInput,
)
from app.ai.capabilities.views import ShowViewInput
from app.ai.llm import ChatChunk, ToolCall
from app.ai.trust import run_capability
from app.domains.guidelines import service as guidelines_service
from app.domains.guidelines.service import get_guideline


def _ctx(db, user):
    return CapabilityContext(db=db, user_id=user.id)


async def _undo(db, user, result):
    registry = build_default_registry()
    undo_capability = registry.get(result.undo.capability)
    await run_capability(
        db,
        user_id=user.id,
        conversation_id=None,
        capability=undo_capability,
        params=undo_capability.input_schema.model_validate(result.undo.params),
    )


def test_guideline_capabilities_declare_their_scopes_and_tiers():
    registry = build_default_registry()

    assert registry.get("guidelines.list").permission_scope is PermissionScope.read
    assert registry.get("guidelines.create").permission_scope is PermissionScope.write
    assert registry.get("guidelines.update").permission_scope is PermissionScope.write
    assert registry.get("guidelines.archive").permission_scope is PermissionScope.write
    assert registry.get("guidelines.list").model_tier is ModelTier.fast


@pytest.mark.asyncio
async def test_guidelines_list_view_component_is_registered(db, sample_user):
    capability = build_default_registry().get("view.show")

    result = await capability.run(
        _ctx(db, sample_user),
        ShowViewInput(component_id="guidelines.list", params={"guidelines": []}),
    )

    assert result.views[0].component_id == "guidelines.list"


@pytest.mark.asyncio
async def test_list_guidelines_capability_reads_guidelines_and_surfaces_a_view(db, sample_user):
    await guidelines_service.create_guideline(
        db, sample_user.id, {"text": "No caffeine after 2pm", "is_hard": True}
    )
    await guidelines_service.create_guideline(db, sample_user.id, {"text": "Walk daily"})

    capability = build_default_registry().get("guidelines.list")
    result = await capability.run(_ctx(db, sample_user), ListGuidelinesInput())

    assert [item["text"] for item in result.output["guidelines"]] == [
        "No caffeine after 2pm",
        "Walk daily",
    ]
    assert len(result.views) == 1
    assert result.views[0].component_id == "guidelines.list"
    assert result.views[0].params["guidelines"][0]["text"] == "No caffeine after 2pm"
    assert result.views[0].params["guidelines"][0]["is_hard"] is True


@pytest.mark.asyncio
async def test_list_guidelines_capability_filters_by_status(db, sample_user):
    await guidelines_service.create_guideline(db, sample_user.id, {"text": "Active rule"})
    archived = await guidelines_service.create_guideline(db, sample_user.id, {"text": "Old rule"})
    await guidelines_service.archive_guideline(db, archived)

    capability = build_default_registry().get("guidelines.list")
    result = await capability.run(_ctx(db, sample_user), ListGuidelinesInput(status="archived"))

    assert [item["text"] for item in result.output["guidelines"]] == ["Old rule"]


@pytest.mark.asyncio
async def test_create_guideline_capability_persists_and_offers_an_undo(db, sample_user):
    capability = build_default_registry().get("guidelines.create")

    result = await capability.run(
        _ctx(db, sample_user),
        CreateGuidelineInput(text="No deep work after 6pm", is_hard=True, dow_mask="MTWTF--"),
    )

    guidelines = await guidelines_service.list_guidelines(db, sample_user.id)
    assert [guideline.text for guideline in guidelines] == ["No deep work after 6pm"]
    assert guidelines[0].is_hard is True
    assert guidelines[0].dow_mask == "MTWTF--"
    assert result.undo is not None
    assert result.undo.capability == "guidelines.archive"
    assert result.undo.params == {"guideline_id": result.output["guideline_id"]}

    await _undo(db, sample_user, result)
    archived = await get_guideline(db, sample_user.id, result.output["guideline_id"])
    assert archived.status == "archived"


@pytest.mark.asyncio
async def test_update_guideline_capability_persists_and_undo_restores_prior_values(db, sample_user):
    guideline = await guidelines_service.create_guideline(
        db, sample_user.id, {"text": "Old rule", "is_hard": False}
    )

    capability = build_default_registry().get("guidelines.update")
    result = await capability.run(
        _ctx(db, sample_user),
        UpdateGuidelineInput(guideline_id=guideline.id, text="New rule", is_hard=True),
    )

    assert result.output["text"] == "New rule"
    updated = await get_guideline(db, sample_user.id, guideline.id)
    assert updated.text == "New rule"
    assert updated.is_hard is True
    assert result.undo is not None
    assert result.undo.capability == "guidelines.update"
    assert result.undo.params["guideline_id"] == guideline.id
    assert result.undo.params["text"] == "Old rule"
    assert result.undo.params["is_hard"] is False

    await _undo(db, sample_user, result)
    restored = await get_guideline(db, sample_user.id, guideline.id)
    assert restored.text == "Old rule"
    assert restored.is_hard is False


@pytest.mark.asyncio
async def test_archive_guideline_capability_soft_deletes_and_offers_an_undo(db, sample_user):
    guideline = await guidelines_service.create_guideline(
        db, sample_user.id, {"text": "Archive me"}
    )

    capability = build_default_registry().get("guidelines.archive")
    result = await capability.run(
        _ctx(db, sample_user), ArchiveGuidelineInput(guideline_id=guideline.id)
    )

    assert result.output["status"] == "archived"
    assert result.undo.capability == "guidelines.update"

    await _undo(db, sample_user, result)
    restored = await get_guideline(db, sample_user.id, guideline.id)
    assert restored.status == "active"


class _ToolCallingLLM:
    """Scripted model: first step calls the Capability, second answers in prose."""

    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        if len(self.calls) == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="Here are your guidelines.")


@pytest.mark.asyncio
async def test_guidelines_are_reachable_conversationally_and_render_a_view(db, sample_user):
    await guidelines_service.create_guideline(db, sample_user.id, {"text": "Walk daily"})

    llm = _ToolCallingLLM("guidelines__list", {})
    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show my guidelines", llm, build_default_registry()
        )
    ]

    view_events = [event for event in events if event.type == "view"]
    assert len(view_events) == 1
    assert view_events[0].view.component_id == "guidelines.list"
    assert view_events[0].view.params["guidelines"][0]["text"] == "Walk daily"
