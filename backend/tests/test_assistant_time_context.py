"""The assistant needs a grounded "now" to resolve relative times.

The model has no clock of its own, so every turn's system prompt carries the
user's current local instant and UTC offset. These tests pin the format of that
context and assert it reaches the model through `stream_turn`.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT, _system_prompt_for, stream_turn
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
