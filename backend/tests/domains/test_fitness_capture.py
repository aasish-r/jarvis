from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.food_lookup import _LLMMacroEstimate
from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.core.models import InputSource
from app.domains.suggestions.models import Suggestion


class _FakeFoodLookupLLM:
    def __init__(self, estimate: _LLMMacroEstimate):
        self.estimate = estimate
        self.calls: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        assert response_model is _LLMMacroEstimate
        self.calls.append(prompt.split('"')[1])
        return self.estimate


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
                confidence=0.69,
            ),
        ]
    )
    with patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "had paneer for lunch", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["input_source_id"]
    assert len(body["suggestions"]) == 1


async def test_capture_weight_at_threshold_saves_without_suggestion(client, auth_headers):
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="weight",
                body_text="Weight is 92.6kg",
                parsed_data={"weight_kg": 92.6},
                confidence=0.70,
            )
        ]
    )
    with patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)):
        response = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Weight is 92.6kg", "source_type": "fitness_page"},
        )

    assert response.status_code == 200, response.text
    assert response.json()["suggestions"] == []
    assert response.json()["saved"][0]["table"] == "weight"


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
                confidence=0.69,
            ),
        ]
    )
    with patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)):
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
        "app.domains.fitness.capture.extract_items",
        AsyncMock(side_effect=RuntimeError("LLM down")),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "anything", "source_type": "fitness_page"},
        )
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"


async def test_capture_user_declared_meal_kcal_flows_to_suggestion(client, auth_headers):
    """End-to-end: 'Had 300 cal chips' → suggestion.parsed_data has kcal=300."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="Had 300 cal chips",
                parsed_data={
                    "meal_type": "snack",
                    "meal_name": "chips",
                    "ingredients": [
                        {
                            "raw_text": "300 cal chips",
                            "name": "chips_xyz_unmatched",
                            "qty": 1,
                            "unit": "serving",
                            "kcal_user_declared": 300,
                        }
                    ],
                    "is_cheat_meal": False,
                },
                confidence=0.69,
            ),
        ]
    )
    # The unmatched ingredient falls through to the LLM food lookup; its estimate
    # (536 kcal/100g) must not override the kcal the user declared.
    lookup_llm = _FakeFoodLookupLLM(_LLMMacroEstimate(kcal=536, protein_g=7, carbs_g=53, fat_g=35))
    with (
        patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)),
        patch("app.domains.fitness.capture.get_llm_client", return_value=lookup_llm),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Had 300 cal chips", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    assert lookup_llm.calls == ["chips_xyz_unmatched"]
    body = r.json()
    sug = body["suggestions"][0]
    pd = sug["parsed_data"]
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)
    assert pd["ingredients"][0]["kcal_source"] == "user_declared"


async def test_capture_user_declared_workout_kcal_flows_to_suggestion(client, auth_headers):
    """End-to-end: 'Burnt 250 cal in yoga' → suggestion.parsed_data has calories_burned=250."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="workout",
                body_text="Burnt 250 cal in yoga",
                parsed_data={
                    "log_type": "workout",
                    "exercise_name": "yoga",
                    "calories_burned_user_declared": 250,
                },
                confidence=0.69,
            ),
        ]
    )
    with patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Burnt 250 cal in yoga", "source_type": "fitness_page"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    sug = body["suggestions"][0]
    pd = sug["parsed_data"]
    assert pd["calories_burned"] == 250
    assert pd["calorie_source"] == "user_declared"
    assert pd["met_value"] is None


async def test_capture_high_confidence_low_quality_meal_is_gated(client, auth_headers):
    """Prod 2026-09-11: confidence alone must not auto-commit a meal whose
    enrichment left an ingredient at 0 kcal. The fitness-page capture path must
    route it to the suggestion bell (same chokepoint as Telegram)."""
    fake = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="Had 800g millet curd rice made with soaked millets and curd",
                parsed_data={
                    "meal_type": "lunch",
                    "meal_name": "millet curd rice",
                    "ingredients": [
                        # millet resolved to 0g / 0 kcal — enrichment failed to
                        # compute it, so the total is not trustworthy.
                        {
                            "name": "millet",
                            "qty": 1,
                            "unit": "serving",
                            "kcal": 0,
                            "source": "llm",
                            "kcal_source": "computed",
                        },
                        {
                            "name": "curd",
                            "qty": 1,
                            "unit": "serving",
                            "kcal": 240,
                            "source": "seed",
                            "kcal_source": "computed",
                        },
                    ],
                    "total_kcal": 240.0,
                    "is_cheat_meal": False,
                },
                confidence=0.95,
            )
        ]
    )

    with (
        patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)),
        patch(
            "app.domains.fitness.capture.enrich_meal_items",
            AsyncMock(return_value=fake.items),
        ),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Had 800g millet curd rice", "source_type": "fitness_page"},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] == []
    assert len(body["suggestions"]) == 1
    assert body["suggestions"][0]["type"] == "meal"


async def test_capture_uses_explicit_request_date_for_input_source_and_extraction_context(
    client, auth_headers, db
):
    fake = FullExtractionResult(items=[])
    with patch(
        "app.domains.fitness.capture.extract_items", AsyncMock(return_value=fake)
    ) as run_mock:
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={
                "text": "Lunch was paneer",
                "source_type": "fitness_page",
                "date": "2026-05-09",
            },
        )
    assert r.status_code == 200, r.text
    assert run_mock.await_args.kwargs["today"].isoformat() == "2026-05-09"
    source = (
        await db.execute(select(InputSource).order_by(InputSource.created_at.desc()))
    ).scalar_one()
    assert source.date.isoformat() == "2026-05-09"
    suggestions = (await db.execute(select(Suggestion))).scalars().all()
    assert suggestions == []
