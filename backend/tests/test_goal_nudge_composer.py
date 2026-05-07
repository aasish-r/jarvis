import pytest

from app.ai.goal_nudge_composer import GoalNudgeComposer, NudgeBody


class FakeLLM:
    def __init__(self, response: NudgeBody | Exception):
        self.response = response
        self.calls: list = []

    async def complete(self, prompt, response_model=None, system_prompt=None):
        self.calls.append({"prompt": prompt, "system": system_prompt})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


async def test_composer_returns_nudge_body():
    llm = FakeLLM(NudgeBody(body_text="Want to get back to Run a marathon?"))
    composer = GoalNudgeComposer(llm)
    result = await composer.compose(
        goal_name="Run a marathon",
        why="I turn 35 next year",
        trigger="slippage",
        last_progress_date="2026-04-15",
        push_level=3,
    )
    assert result.body_text == "Want to get back to Run a marathon?"


async def test_composer_passes_inputs_into_prompt():
    llm = FakeLLM(NudgeBody(body_text="x"))
    composer = GoalNudgeComposer(llm)
    await composer.compose(
        goal_name="Marathon",
        why="I turn 35",
        trigger="slippage",
        last_progress_date="2026-04-15",
        push_level=3,
    )
    call = llm.calls[0]
    combined = call["system"] + "\n" + call["prompt"]
    assert "Marathon" in combined
    assert "I turn 35" in combined
    assert "slippage" in combined.lower()


async def test_composer_raises_on_llm_failure():
    llm = FakeLLM(RuntimeError("boom"))
    composer = GoalNudgeComposer(llm)
    with pytest.raises(RuntimeError):
        await composer.compose(
            goal_name="x",
            why="",
            trigger="slippage",
            last_progress_date=None,
            push_level=3,
        )
