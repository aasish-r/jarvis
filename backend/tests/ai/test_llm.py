import json
from datetime import date
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import litellm
import pytest
from pydantic import BaseModel

from app.ai.capabilities.contract import CapabilityContext
from app.ai.llm import (
    ANTHROPIC_MAX_TOKENS,
    ChatChunk,
    LiteLLMClient,
    LLMClient,
    ToolCall,
    get_llm_client,
)
from app.ai.schemas import FullExtractionResult
from app.config import settings


def response(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=None))]
    )


def tool_call_response(
    arguments: dict | str,
    *,
    name: str = "tasks__create",
    call_id: str = "call_1",
) -> SimpleNamespace:
    """One non-streaming completion that requests a single tool call."""
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            id=call_id,
                            function=SimpleNamespace(name=name, arguments=raw),
                        )
                    ],
                )
            )
        ]
    )


def delta(content: str | None = None, tool_calls: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=content, tool_calls=tool_calls))]
    )


def tool_call_fragment(
    index: int, id: str = "", name: str = "", arguments: str = ""
) -> SimpleNamespace:
    return SimpleNamespace(
        index=index, id=id, function=SimpleNamespace(name=name, arguments=arguments)
    )


async def _stream(chunks: list[SimpleNamespace]):
    for chunk in chunks:
        yield chunk


@pytest.fixture
def mock_acompletion():
    with patch("app.ai.llm.acompletion", new_callable=AsyncMock) as mocked:
        yield mocked


@pytest.mark.asyncio
async def test_complete_repairs_bad_json_once(mock_acompletion):
    valid_weight_json = json.dumps(
        {
            "items": [
                {
                    "type": "weight",
                    "body_text": "92.6kg",
                    "parsed_data": {"weight_kg": 92.6},
                    "confidence": 0.9,
                }
            ]
        }
    )
    mock_acompletion.side_effect = [response("not json"), response(valid_weight_json)]
    client = LiteLLMClient(model="test")

    result = await client.complete("Weight is 92.6kg", response_model=FullExtractionResult)

    assert result.items[0].confidence == 0.9
    assert mock_acompletion.await_count == 2


@pytest.mark.asyncio
async def test_complete_raises_after_one_failed_repair(mock_acompletion):
    mock_acompletion.side_effect = [response("not json"), response("still not json")]
    client = LiteLLMClient(model="test")

    with pytest.raises(json.JSONDecodeError):
        await client.complete("Weight is 92.6kg", response_model=FullExtractionResult)

    assert mock_acompletion.await_count == 2


@pytest.mark.asyncio
async def test_complete_repairs_validation_error_with_request_context(mock_acompletion):
    invalid_weight_json = json.dumps(
        {
            "items": [
                {
                    "type": "weight",
                    "body_text": "92.6kg",
                    "parsed_data": {"weight_kg": 92.6},
                    "confidence": 1.1,
                }
            ]
        }
    )
    valid_weight_json = invalid_weight_json.replace("1.1", "0.9")
    mock_acompletion.side_effect = [response(invalid_weight_json), response(valid_weight_json)]
    client = LiteLLMClient(model="test")

    result = await client.complete("Weight is 92.6kg", response_model=FullExtractionResult)

    repair_prompt = mock_acompletion.await_args_list[1].kwargs["messages"][-1]["content"]
    assert result.items[0].confidence == 0.9
    assert "Weight is 92.6kg" in repair_prompt
    assert "less than or equal to 1" in repair_prompt


def test_get_llm_client_returns_configured_litellm_client():
    client = cast(LiteLLMClient, get_llm_client())

    assert isinstance(client, LiteLLMClient)
    assert client.model == settings.llm_model
    assert client.api_key == settings.llm_api_key


def test_get_llm_client_model_override_keeps_settings_api_key():
    client = cast(LiteLLMClient, get_llm_client(model="custom/model"))

    assert client.model == "custom/model"
    assert client.api_key == settings.llm_api_key


def test_litellm_client_satisfies_llm_client_protocol():
    client = LiteLLMClient(model="test")

    assert isinstance(client, LLMClient)
    assert all(
        callable(getattr(client, method))
        for method in ("complete", "complete_tool_call", "stream", "stream_chat")
    )


def test_get_llm_client_satisfies_llm_client_protocol():
    assert isinstance(get_llm_client(), LLMClient)


@pytest.mark.asyncio
async def test_complete_through_seam_with_response_model(mock_acompletion):
    class Greeting(BaseModel):
        greeting: str

    mock_acompletion.return_value = response('{"greeting": "hello"}')

    result = await get_llm_client().complete("Say hello", response_model=Greeting)

    assert isinstance(result, Greeting)
    assert result.greeting == "hello"
    assert mock_acompletion.await_args.kwargs["model"] == settings.llm_model


# --- the one-shot tool-call seam (ADR-0047) ---------------------------------


@pytest.mark.asyncio
async def test_complete_tool_call_returns_the_requested_call(mock_acompletion):
    mock_acompletion.return_value = tool_call_response({"title": "Write the spec"})
    tool = {"type": "function", "function": {"name": "tasks__create"}}
    client = LiteLLMClient(model="test")

    call = await client.complete_tool_call("write the spec", [tool], system_prompt="be a parser")

    assert call == ToolCall(
        id="call_1", name="tasks__create", arguments={"title": "Write the spec"}
    )
    sent = mock_acompletion.await_args.kwargs
    assert sent["tools"] == [tool]
    assert sent["tool_choice"] == "auto"
    assert sent["timeout"] == 60.0
    assert sent["messages"] == [
        {"role": "system", "content": "be a parser"},
        {"role": "user", "content": "write the spec"},
    ]


@pytest.mark.asyncio
async def test_complete_tool_call_returns_none_when_no_tool_is_requested(mock_acompletion):
    mock_acompletion.return_value = response("I would rather not call a tool")
    client = LiteLLMClient(model="test")

    call = await client.complete_tool_call("anything", [{"type": "function"}])

    assert call is None


@pytest.mark.asyncio
async def test_complete_tool_call_bad_arguments_return_none(mock_acompletion):
    mock_acompletion.return_value = tool_call_response("not json")
    client = LiteLLMClient(model="test")

    call = await client.complete_tool_call("anything", [{"type": "function"}])

    assert call is None


@pytest.mark.asyncio
async def test_complete_tool_call_reuses_the_transient_retry(mock_acompletion):
    timeout_exc = litellm.Timeout(
        message="Connection timed out", model="test", llm_provider="deepseek"
    )
    mock_acompletion.side_effect = [timeout_exc, tool_call_response({"title": "x"})]
    client = LiteLLMClient(model="test")

    with patch("app.ai.llm.asyncio.sleep", new=AsyncMock()):
        call = await client.complete_tool_call("anything", [{"type": "function"}])

    assert call is not None
    assert call.arguments == {"title": "x"}
    assert mock_acompletion.await_count == 2


@pytest.mark.asyncio
async def test_stream_yields_text_deltas_only(mock_acompletion):
    mock_acompletion.return_value = _stream([delta("Hel"), delta(None), delta("lo")])
    client = LiteLLMClient(model="test")

    text = "".join([token async for token in client.stream("Say hello")])

    assert text == "Hello"


@pytest.mark.asyncio
async def test_stream_chat_prepends_system_prompt_and_passes_tools(mock_acompletion):
    mock_acompletion.return_value = _stream([delta("ok")])
    tools = [{"type": "function", "function": {"name": "log_weight"}}]
    client = LiteLLMClient(model="test")

    chunks = [
        chunk
        async for chunk in client.stream_chat(
            [{"role": "user", "content": "hi"}], system_prompt="be terse", tools=tools
        )
    ]

    assert [chunk.text for chunk in chunks] == ["ok"]
    sent = mock_acompletion.await_args.kwargs
    assert sent["messages"] == [
        {"role": "system", "content": "be terse"},
        {"role": "user", "content": "hi"},
    ]
    assert sent["tools"] == tools
    assert sent["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_stream_chat_accumulates_tool_call_fragments(mock_acompletion):
    mock_acompletion.return_value = _stream(
        [
            delta(tool_calls=[tool_call_fragment(0, id="call_1", name="log_weight")]),
            delta(tool_calls=[tool_call_fragment(0, arguments='{"kg": 92.6}')]),
        ]
    )
    client = LiteLLMClient(model="test")

    chunks = [chunk async for chunk in client.stream_chat([{"role": "user", "content": "hi"}])]

    assert chunks == [
        ChatChunk(tool_call=ToolCall(id="call_1", name="log_weight", arguments={"kg": 92.6}))
    ]


@pytest.mark.asyncio
async def test_stream_chat_bad_tool_arguments_degrade_to_empty_dict(mock_acompletion):
    mock_acompletion.return_value = _stream(
        [
            delta(
                tool_calls=[
                    tool_call_fragment(0, id="call_1", name="log_weight", arguments="not json")
                ]
            )
        ]
    )
    client = LiteLLMClient(model="test")

    chunks = [chunk async for chunk in client.stream_chat([{"role": "user", "content": "hi"}])]

    assert chunks == [ChatChunk(tool_call=ToolCall(id="call_1", name="log_weight", arguments={}))]


class _SeamClient:
    """A protocol-only fake: no adapter and no ``model`` alias (ADR-0010)."""

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        return "ok"

    async def complete_tool_call(self, prompt, tools, system_prompt=None):
        return None

    def stream(self, prompt, system_prompt=None):
        raise NotImplementedError

    def stream_chat(self, messages, system_prompt=None, tools=None):
        raise NotImplementedError


def test_capability_context_uses_the_injected_llm_factory():
    client = _SeamClient()
    aliases: list[str | None] = []
    context = CapabilityContext(
        db=None,
        user_id="u-1",
        today=date.today(),
        llm_factory=lambda alias: aliases.append(alias) or client,
    )

    assert isinstance(client, LLMClient)
    assert context.llm("planning") is client
    assert aliases == ["planning"]


def test_capability_context_defaults_to_the_patchable_production_factory(monkeypatch):
    client = _SeamClient()
    aliases: list[str | None] = []

    def fake_factory(alias=None):
        aliases.append(alias)
        return client

    monkeypatch.setattr("app.ai.llm.get_llm_client", fake_factory)
    context = CapabilityContext(db=None, user_id="u-1", today=date.today())

    assert context.llm() is client
    assert context.llm("extraction") is client
    assert aliases == [None, "extraction"]


# --- provider-specific request params ---------------------------------------

ANTHROPIC_MODEL = "anthropic/claude-haiku-5-5"
OTHER_MODEL = "deepseek/deepseek-chat"


def test_anthropic_max_tokens_constant():
    assert ANTHROPIC_MAX_TOKENS == 16000


@pytest.mark.asyncio
async def test_anthropic_complete_drops_temperature_and_sets_max_tokens(mock_acompletion):
    mock_acompletion.return_value = response("hi")
    client = LiteLLMClient(model=ANTHROPIC_MODEL)

    await client.complete("p", temperature=0)

    sent = mock_acompletion.await_args.kwargs
    assert "temperature" not in sent
    assert sent["max_tokens"] == ANTHROPIC_MAX_TOKENS


@pytest.mark.asyncio
async def test_anthropic_json_repair_retry_keeps_max_tokens_without_temperature(mock_acompletion):
    class Out(BaseModel):
        a: int

    mock_acompletion.side_effect = [response("nope"), response('{"a": 1}')]
    client = LiteLLMClient(model=ANTHROPIC_MODEL)

    await client.complete("p", response_model=Out, temperature=0.0)

    assert mock_acompletion.await_count == 2
    for call in mock_acompletion.await_args_list:
        assert "temperature" not in call.kwargs
        assert call.kwargs["max_tokens"] == ANTHROPIC_MAX_TOKENS


@pytest.mark.asyncio
async def test_anthropic_complete_tool_call_sets_max_tokens(mock_acompletion):
    mock_acompletion.return_value = tool_call_response({"title": "x"})
    client = LiteLLMClient(model=ANTHROPIC_MODEL)

    await client.complete_tool_call("p", [{"type": "function", "function": {"name": "t"}}])

    assert mock_acompletion.await_args.kwargs["max_tokens"] == ANTHROPIC_MAX_TOKENS


@pytest.mark.asyncio
async def test_anthropic_stream_chat_sets_max_tokens(mock_acompletion):
    mock_acompletion.return_value = _stream([delta("ok")])
    client = LiteLLMClient(model=ANTHROPIC_MODEL)

    _ = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]

    sent = mock_acompletion.await_args.kwargs
    assert sent["max_tokens"] == ANTHROPIC_MAX_TOKENS
    assert "temperature" not in sent


@pytest.mark.asyncio
async def test_other_provider_forwards_temperature_and_sets_no_max_tokens(mock_acompletion):
    mock_acompletion.return_value = response("hi")
    client = LiteLLMClient(model=OTHER_MODEL)

    await client.complete("p", temperature=0)

    sent = mock_acompletion.await_args.kwargs
    assert sent["temperature"] == 0
    assert "max_tokens" not in sent


@pytest.mark.asyncio
async def test_other_provider_tool_call_and_stream_set_no_max_tokens(mock_acompletion):
    client = LiteLLMClient(model=OTHER_MODEL)
    mock_acompletion.return_value = tool_call_response({"title": "x"})
    await client.complete_tool_call("p", [{"type": "function", "function": {"name": "t"}}])
    assert "max_tokens" not in mock_acompletion.await_args.kwargs

    mock_acompletion.return_value = _stream([delta("ok")])
    _ = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
    assert "max_tokens" not in mock_acompletion.await_args.kwargs


@pytest.mark.asyncio
async def test_complete_tells_the_model_the_response_schema(mock_acompletion):
    class Audit(BaseModel):
        guideline_id: str
        reasoning: str

    mock_acompletion.return_value = response('{"guideline_id": "g1", "reasoning": "ok"}')
    client = LiteLLMClient(model="test")

    result = await client.complete("p", response_model=Audit, system_prompt="You audit days.")

    assert result.reasoning == "ok"
    system, user = mock_acompletion.await_args.kwargs["messages"]
    assert system["role"] == "system"
    assert system["content"].startswith("You audit days.")
    assert '"reasoning"' in system["content"] and '"guideline_id"' in system["content"]
    assert user == {"role": "user", "content": "p"}


@pytest.mark.asyncio
async def test_complete_without_response_model_sends_no_schema(mock_acompletion):
    mock_acompletion.return_value = response("hello")
    client = LiteLLMClient(model="test")

    await client.complete("p")
    assert mock_acompletion.await_args.kwargs["messages"] == [{"role": "user", "content": "p"}]

    await client.complete("p", system_prompt="s")
    assert mock_acompletion.await_args.kwargs["messages"][0] == {"role": "system", "content": "s"}


@pytest.mark.asyncio
async def test_repair_retry_keeps_the_schema(mock_acompletion):
    class Out(BaseModel):
        reasoning: str

    mock_acompletion.side_effect = [response('{"reason": "x"}'), response('{"reasoning": "x"}')]
    client = LiteLLMClient(model="test")

    result = await client.complete("p", response_model=Out)

    assert result.reasoning == "x"
    repair_system = mock_acompletion.await_args_list[1].kwargs["messages"][0]
    assert repair_system["role"] == "system" and '"reasoning"' in repair_system["content"]
