"""Settings & preferences Capabilities (#30).

Seam 2: each Capability's ``run`` is exercised against the real test database,
asserting the domain effect. Seam 1: ``stream_turn`` is driven with a scripted
model to assert that low-risk preferences auto-apply and are echoed back.
"""

import json
from datetime import date

from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.settings import (
    ReadSettingsInput,
    UpdateSettingsInput,
)
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.core.models import User
from app.domains.assistant_actions.models import AssistantAction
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

    assert {"settings.read", "settings.update"} <= names


def test_settings_capabilities_declare_their_scopes():
    registry = build_default_registry()

    read = registry.get("settings.read")
    assert read.permission_scope is PermissionScope.read

    update = registry.get("settings.update")
    assert update.permission_scope is PermissionScope.write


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
