"""Settings & preferences Capabilities (#30).

Seam 2: each Capability's ``run`` is exercised against the real test database,
asserting the domain effect. Seam 1: ``stream_turn`` is driven with a scripted
model to assert that low-risk preferences auto-apply and are echoed back, while
impactful settings stage a destructive confirmation instead of applying.
"""

import json
from datetime import date

from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.settings import (
    ReadSettingsInput,
    UpdateImpactfulSettingsInput,
    UpdateSettingsInput,
)
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.core.models import User
from app.domains.assistant_actions.models import AssistantAction, PendingAction
from app.domains.profiles.models import UserProfile
from app.domains.settings.service import get_or_create


class ToolCallThenEchoLLM:
    """Scripted model: call a Capability, then echo the summary it returned."""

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
            return
        for message in reversed(messages):
            if message.get("role") == "tool":
                payload = json.loads(message["content"])
                yield ChatChunk(text=payload.get("summary", "Done."))
                return
        yield ChatChunk(text="Done.")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _turn(db, user_id, llm):
    return [
        event
        async for event in stream_turn(
            db, user_id, "change my settings", llm, build_default_registry()
        )
    ]


def test_registry_exposes_settings_capabilities():
    registry = build_default_registry()

    names = {capability.name for capability in registry.all()}

    assert {"settings.read", "settings.update", "settings.update_impactful"} <= names


def test_settings_capabilities_declare_their_scopes():
    registry = build_default_registry()

    read = registry.get("settings.read")
    assert read.permission_scope is PermissionScope.read

    update = registry.get("settings.update")
    assert update.permission_scope is PermissionScope.write

    impactful = registry.get("settings.update_impactful")
    assert impactful.permission_scope is PermissionScope.destructive


def test_low_risk_input_excludes_impactful_settings():
    """Impactful fields are only reachable through the destructive Capability."""
    low_risk_fields = set(UpdateSettingsInput.model_fields)
    impactful_fields = set(UpdateImpactfulSettingsInput.model_fields)

    assert "allow_destructive_actions" not in low_risk_fields
    assert "telegram_chat_id" not in low_risk_fields
    assert {"allow_destructive_actions", "telegram_chat_id"} <= impactful_fields


async def test_read_settings_capability_returns_settings_preferences_and_profile(db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    settings.push_level = 4
    sample_user.preferences = {"theme": "warm"}
    db.add(UserProfile(user_id=sample_user.id, birth_year=1990, height_cm=180.0))
    await db.flush()

    capability = build_default_registry().get("settings.read")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()), ReadSettingsInput()
    )

    assert result.output["push_level"] == 4
    assert result.output["preferences"] == {"theme": "warm"}
    assert result.output["name"] == "S"
    assert result.output["profile"]["birth_year"] == 1990
    assert result.output["profile"]["height_cm"] == 180.0


async def test_update_settings_capability_applies_low_risk_changes(db, sample_user):
    capability = build_default_registry().get("settings.update")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        UpdateSettingsInput(push_level=5, name="Aasish", preferences={"theme": "dark"}),
    )

    settings = await get_or_create(db, sample_user.id)
    assert settings.push_level == 5
    assert sample_user.name == "Aasish"
    assert sample_user.preferences == {"theme": "dark"}
    assert "push level" in result.output["summary"].lower()
    assert result.undo is not None
    assert result.undo.capability == "settings.update"
    assert result.undo.params["push_level"] == 3
    assert result.undo.params["name"] == "S"


async def test_update_settings_capability_offers_undo_that_restores_preferences(db, sample_user):
    sample_user.preferences = {"theme": "light", "density": "cozy"}
    await db.flush()
    capability = build_default_registry().get("settings.update")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        UpdateSettingsInput(preferences={"theme": "dark"}),
    )
    assert sample_user.preferences == {"theme": "dark", "density": "cozy"}

    # Replaying the recorded undo restores the prior preferences exactly.
    undo_params = UpdateSettingsInput.model_validate(result.undo.params)
    await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()), undo_params
    )

    assert sample_user.preferences == {"theme": "light", "density": "cozy"}


async def test_update_impactful_settings_capability_applies_destructive_settings(db, sample_user):
    capability = build_default_registry().get("settings.update_impactful")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        UpdateImpactfulSettingsInput(allow_destructive_actions=True),
    )

    settings = await get_or_create(db, sample_user.id)
    assert settings.allow_destructive_actions is True
    assert "destructive" in result.output["summary"].lower()
    assert result.undo is None


async def test_turn_auto_applies_low_risk_setting_and_reports_the_change(db, sample_user):
    llm = ToolCallThenEchoLLM("settings__update", {"push_level": 5})

    events = await _turn(db, sample_user.id, llm)

    settings = await get_or_create(db, sample_user.id)
    assert settings.push_level == 5
    assert [event for event in events if event.type == "confirmation"] == []

    actions = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(actions) == 1
    assert actions[0].capability_name == "settings.update"

    # The change is echoed back to the model so the Assistant can report it...
    tool_messages = [m for m in llm.calls[-1]["messages"] if m.get("role") == "tool"]
    assert "push level" in tool_messages[-1]["content"].lower()
    # ...and the Assistant's reply carries it to the user.
    done = [event for event in events if event.type == "done"][0]
    assert "push level" in done.message.content.lower()
    assert "5" in done.message.content


async def test_turn_stages_an_impactful_setting_change_for_confirmation(db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    settings.allow_destructive_actions = True
    await db.flush()

    llm = ToolCallThenEchoLLM("settings__update_impactful", {"allow_destructive_actions": False})
    events = await _turn(db, sample_user.id, llm)

    still_on = await get_or_create(db, sample_user.id)
    assert still_on.allow_destructive_actions is True

    confirmations = [event for event in events if event.type == "confirmation"]
    assert len(confirmations) == 1
    assert confirmations[0].view.component_id == "assistant.confirmation"
    assert "destructive" in confirmations[0].view.params["summary"].lower()

    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(pending) == 1
    assert pending[0].capability_name == "settings.update_impactful"


async def test_approved_impactful_setting_change_is_applied(client, db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    settings.allow_destructive_actions = True
    await db.flush()

    llm = ToolCallThenEchoLLM("settings__update_impactful", {"allow_destructive_actions": False})
    await _turn(db, sample_user.id, llm)
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    await db.refresh(settings)
    assert settings.allow_destructive_actions is False


async def test_undo_route_restores_a_low_risk_setting_change(client, db, sample_user):
    llm = ToolCallThenEchoLLM("settings__update", {"push_level": 5})
    await _turn(db, sample_user.id, llm)
    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    settings = await get_or_create(db, sample_user.id)
    await db.refresh(settings)
    assert settings.push_level == 3


async def test_turn_blocks_impactful_change_when_destructive_actions_disabled(db, sample_user):
    # default: allow_destructive_actions is False
    llm = ToolCallThenEchoLLM("settings__update_impactful", {"allow_destructive_actions": True})
    events = await _turn(db, sample_user.id, llm)

    settings = await get_or_create(db, sample_user.id)
    assert settings.allow_destructive_actions is False
    assert [event for event in events if event.type == "confirmation"] == []
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert pending == []


async def test_read_settings_is_user_scoped(db, sample_user):
    other = User(email="other-settings@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_settings = await get_or_create(db, other.id)
    other_settings.push_level = 1
    await db.flush()

    capability = build_default_registry().get("settings.read")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()), ReadSettingsInput()
    )

    assert result.output["push_level"] == 3
