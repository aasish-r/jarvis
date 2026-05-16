from unittest.mock import AsyncMock, patch

import pytest

from app.ai.schemas import ExtractedItem, FullExtractionResult


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "c@e.com", "password": "p", "name": "C"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_capture_returns_suggestions(client, auth_headers):
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="200g paneer",
                parsed_data={
                    "meal_type": "lunch",
                    "meal_name": "paneer",
                    "ingredients": [],
                    "is_cheat_meal": False,
                },
            ),
        ]
    )
    with patch("app.ai.extraction.ExtractionEngine.run", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "had paneer for lunch", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["input_source_id"]
    assert len(body["suggestions"]) == 1


async def test_capture_validates_empty_text(client, auth_headers):
    r = await client.post(
        "/api/fitness/capture",
        headers=auth_headers,
        json={"text": "", "source_type": "fitness_page"},
    )
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


async def test_capture_suggestion_includes_full_shape(client, auth_headers):
    """CaptureSuggestion must mirror SuggestionResponse — include
    created_at, input_source_id, goal_id, goal_name so the frontend Suggestion
    type renders correctly (timestamps, goal links)."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="200g paneer",
                parsed_data={
                    "meal_type": "lunch",
                    "meal_name": "paneer",
                    "ingredients": [],
                    "is_cheat_meal": False,
                },
            ),
        ]
    )
    with patch("app.ai.extraction.ExtractionEngine.run", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "had paneer for lunch", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["suggestions"]) == 1
    s = body["suggestions"][0]
    # Required keys per frontend Suggestion type
    assert "id" in s
    assert "type" in s
    assert "body_text" in s
    assert "parsed_data" in s
    assert "created_at" in s and s["created_at"] is not None
    assert "input_source_id" in s
    assert s["input_source_id"] == body["input_source_id"]
    assert "goal_id" in s  # may be null
    assert "goal_name" in s  # may be null


async def test_capture_extraction_failure_returns_500(client, auth_headers):
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(side_effect=RuntimeError("LLM down")),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "anything", "source_type": "fitness_page"},
        )
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"
