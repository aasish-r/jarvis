"""The assistant needs a grounded "now" to resolve relative times.

The model has no clock of its own, so every turn's system prompt carries the
user's current local instant and UTC offset. These tests pin the format of that
context and assert it reaches the model through `stream_turn`.
"""

import ast
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel

from app.ai import capabilities as capabilities_package
from app.ai import trust
from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT, _system_prompt_for, stream_turn
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
)
from app.ai.llm import ChatChunk
from app.core.time import today


def test_system_prompt_appends_the_local_time_and_offset():
    moment = datetime(2026, 9, 16, 14, 30, tzinfo=ZoneInfo("Asia/Kolkata"))

    prompt = _system_prompt_for(moment)

    assert prompt.startswith(ASSISTANT_SYSTEM_PROMPT)
    assert "current local date and time is Wednesday, September 16, 2026 at 14:30" in prompt
    assert "UTC+05:30" in prompt


class _CapturingLLM:
    def __init__(self):
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        yield ChatChunk(text="Logged it.")


@pytest.mark.asyncio
async def test_turn_gives_the_model_the_user_local_clock(db, sample_user):
    llm = _CapturingLLM()

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "log a 15 minute work meeting in 30 mins", llm
        )
    ]

    assert events[-1].type == "done"
    prompt = llm.system_prompts[0]
    local_today = await today(db, sample_user.id)
    assert "current local date and time is" in prompt
    assert local_today.strftime("%B") in prompt
    assert f"{local_today.day}, {local_today.year}" in prompt
    # sample_user defaults to Asia/Kolkata, so the offset is deterministic.
    assert "UTC+05:30" in prompt


class _EmptyInput(BaseModel):
    pass


@pytest.mark.asyncio
async def test_trust_seam_populates_a_user_local_today(db, sample_user):
    captured: dict[str, object] = {}

    async def _probe(context: CapabilityContext, params: _EmptyInput) -> CapabilityResult:
        captured["today"] = context.today
        return CapabilityResult(output={})

    probe = Capability(
        name="test.probe_today",
        description="Capture the context.today the trust seam resolves.",
        input_schema=_EmptyInput,
        permission_scope=PermissionScope.read,
        run=_probe,
    )

    await trust.run_capability(
        db,
        user_id=sample_user.id,
        conversation_id=None,
        capability=probe,
        params=_EmptyInput(),
    )

    assert captured["today"] == await today(db, sample_user.id)


def _server_clock_calls(source: str) -> list[str]:
    tree = ast.parse(source)
    offenders: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "today"
        ):
            offenders.append(f"{ast.unparse(node.func.value)}.today()")
    return offenders


def test_capabilities_never_read_the_server_clock():
    capabilities_dir = Path(capabilities_package.__file__).parent
    offenders: dict[str, list[str]] = {}
    for path in sorted(capabilities_dir.glob("*.py")):
        calls = _server_clock_calls(path.read_text())
        if calls:
            offenders[path.name] = calls
    assert offenders == {}, f"capabilities read the server clock: {offenders}"
