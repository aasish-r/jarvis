import json
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.llm import LiteLLMClient, LLMClient, get_llm_client
from app.ai.schemas import FullExtractionResult
from app.config import settings


def response(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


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
        callable(getattr(client, method)) for method in ("complete", "stream", "stream_chat")
    )
