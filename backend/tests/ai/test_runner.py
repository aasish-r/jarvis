from dataclasses import dataclass

from pydantic import BaseModel

from app.ai.runner import LLMTask, Prompt


class _Output(BaseModel):
    value: str


@dataclass(frozen=True)
class _Input:
    text: str


class _RecordingLLM:
    def __init__(self, output):
        self.output = output
        self.calls: list[dict] = []

    async def complete(self, prompt, **kwargs):
        self.calls.append({"prompt": prompt, **kwargs})
        return self.output


async def test_run_renders_prompt_and_returns_parsed_output():
    llm = _RecordingLLM(_Output(value="ok"))
    task = LLMTask(
        render=lambda payload: Prompt(system="sys", user=f"user:{payload.text}"),
        response_model=_Output,
    )

    result = await task.run(llm, _Input(text="hello"))

    assert result.value == "ok"
    assert llm.calls[0]["prompt"] == "user:hello"
    assert llm.calls[0]["system_prompt"] == "sys"
    assert "temperature" not in llm.calls[0]


async def test_run_passes_temperature_when_set():
    llm = _RecordingLLM(_Output(value="ok"))
    task = LLMTask(
        render=lambda payload: Prompt(system="sys", user=payload.text),
        response_model=_Output,
        temperature=0.0,
    )

    await task.run(llm, _Input(text="hello"))

    assert llm.calls[0]["temperature"] == 0.0


async def test_run_applies_audit_to_parsed_output():
    llm = _RecordingLLM(_Output(value="raw"))
    task = LLMTask(
        render=lambda payload: Prompt(system="sys", user=payload.text),
        response_model=_Output,
        audit=lambda _payload, output: output.model_copy(update={"value": "audited"}),
    )

    result = await task.run(llm, _Input(text="hello"))

    assert result.value == "audited"
