from unittest.mock import AsyncMock, patch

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
