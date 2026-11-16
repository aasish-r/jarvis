from unittest.mock import AsyncMock, patch

import litellm
import pytest

from app.ai.llm import LiteLLMClient


async def test_complete_returns_string():
    client = LiteLLMClient(model="test-model", api_key="test-key")
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock()]
    mock_response.choices[0].message.content = "Hello world"

    with patch("app.ai.llm.acompletion", return_value=mock_response):
        result = await client.complete("Say hello")
        assert result == "Hello world"


async def test_complete_with_response_model():
    from pydantic import BaseModel

    class TestModel(BaseModel):
        greeting: str

    client = LiteLLMClient(model="test-model", api_key="test-key")
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock()]
    mock_response.choices[0].message.content = '{"greeting": "hello"}'

    with patch("app.ai.llm.acompletion", return_value=mock_response):
        result = await client.complete("Say hello", response_model=TestModel)
        assert isinstance(result, TestModel)
        assert result.greeting == "hello"


async def test_a_parse_failure_logs_field_paths_never_model_output(caplog):
    """Model output can echo private input (an email body); the log keeps only
    the error type and the failing field paths, never the values (#354)."""
    from pydantic import BaseModel

    class TestModel(BaseModel):
        amount: int

    client = LiteLLMClient(model="test-model", api_key="test-key")
    bad, good = AsyncMock(), AsyncMock()
    bad.choices = [AsyncMock()]
    bad.choices[0].message.content = '{"amount": "RAJESH KUMAR a/c 50100123454321"}'
    good.choices = [AsyncMock()]
    good.choices[0].message.content = '{"amount": 5}'

    with patch("app.ai.llm.acompletion", side_effect=[bad, good]), caplog.at_level("DEBUG"):
        result = await client.complete("x", response_model=TestModel)

    assert result.amount == 5
    assert "RAJESH" not in caplog.text and "50100123454321" not in caplog.text
    assert "ValidationError fields=amount" in caplog.text


async def test_complete_retries_once_on_timeout():
    """Regression: deepseek's public API occasionally read-times-out at 30s on
    short prompts (caught a "Had 400g watermelon pulp" telegram message in
    prod 2026-05-28, dropping the meal log to a journal append). One retry
    covers transient timeouts without making the user wait three full attempts."""
    client = LiteLLMClient(model="test-model", api_key="test-key")
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock()]
    mock_response.choices[0].message.content = "recovered"

    timeout_exc = litellm.Timeout(
        message="Connection timed out", model="test-model", llm_provider="deepseek"
    )

    with (
        patch(
            "app.ai.llm.acompletion",
            side_effect=[timeout_exc, mock_response],
        ) as mock_completion,
        patch("app.ai.llm.asyncio.sleep", new=AsyncMock()),
    ):
        result = await client.complete("anything")

    assert result == "recovered"
    assert mock_completion.call_count == 2


async def test_complete_raises_after_max_attempts():
    """If both attempts time out, the last exception propagates so callers can
    surface the failure to the user (telegram inbound's `error=True` branch)."""
    client = LiteLLMClient(model="test-model", api_key="test-key")
    timeout_exc = litellm.Timeout(
        message="Connection timed out", model="test-model", llm_provider="deepseek"
    )

    with (
        patch(
            "app.ai.llm.acompletion",
            side_effect=[timeout_exc, timeout_exc],
        ) as mock_completion,
        patch("app.ai.llm.asyncio.sleep", new=AsyncMock()),
        pytest.raises(litellm.Timeout),
    ):
        await client.complete("anything")

    assert mock_completion.call_count == 2


async def test_complete_does_not_retry_non_transient():
    """Validation errors / bad responses must NOT be retried — they aren't
    transient and a retry just burns latency before the same failure."""
    client = LiteLLMClient(model="test-model", api_key="test-key")

    with (
        patch(
            "app.ai.llm.acompletion",
            side_effect=ValueError("malformed"),
        ) as mock_completion,
        pytest.raises(ValueError),
    ):
        await client.complete("anything")

    assert mock_completion.call_count == 1


def test_tool_calling_imports_without_the_optional_mcp_extra():
    """Regression: on 2026-10-21 an image rebuild resolved litellm 1.106.1,
    whose tool path eagerly imports the MCP handler; that handler needs the
    optional `mcp` extra, so every assistant turn (which always sends tools)
    died with `ModuleNotFoundError: No module named 'mcp'` and the user saw
    only "Sorry, something went wrong." The image builds from pyproject, so
    the pin plus this import guard is what keeps the tool path installable
    without an extra the app does not use."""
    from litellm.responses.mcp.chat_completions_handler import acompletion_with_mcp

    assert callable(acompletion_with_mcp)
