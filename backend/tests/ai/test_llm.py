import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.llm import LiteLLMClient
from app.ai.schemas import FullExtractionResult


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
