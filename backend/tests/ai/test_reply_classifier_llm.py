import pytest

from app.ai.llm import LiteLLMClient


class _FakeLLM(LiteLLMClient):
    def __init__(self, payload):
        self._payload = payload

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        return response_model.model_validate(self._payload)


@pytest.mark.asyncio
async def test_reply_llm_classifies_into_actions():
    from app.ai.reply_classifier_llm import classify_reply_with_llm

    fake = _FakeLLM(
        {"actions": [{"action": "complete"}, {"action": "comment", "body": "receipt attached"}]}
    )
    actions = await classify_reply_with_llm(
        fake,
        task_title="Pick up dry cleaning",
        task_status="confirmed",
        text="done, here's the receipt",
    )
    assert [a.action for a in actions] == ["complete", "comment"]
