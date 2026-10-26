import json
from datetime import date
from unittest.mock import AsyncMock, patch

from sqlalchemy import func, select

from app.core.models import InputSource
from app.domains.health.models import HealthIssue, HealthOccurrence
from app.domains.health.suggestion_router import router
from app.domains.suggestions.models import Suggestion
from app.main import app

if not any(
    getattr(route, "path", None) == "/api/health/suggestions/{suggestion_id}/confirm"
    for route in app.routes
):
    app.include_router(router)


def _mock_llm_response(content: str) -> AsyncMock:
    response = AsyncMock()
    response.choices = [AsyncMock()]
    response.choices[0].message.content = content
    return response


async def test_high_confidence_journal_health_items_are_saved_and_reextracted(client, db):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "health-journal@e.com", "password": "p", "name": "Health"},
    )
    headers = {"Authorization": f"Bearer {registered.json()['token']}"}
    journal = await client.put(
        "/api/journal/2026-07-25",
        headers=headers,
        json={"text": "My legs were swollen after trekking"},
    )

    triage = json.dumps({"has_physical_health_issues": True, "has_mental_health_issues": True})
    extracted = json.dumps(
        {
            "items": [
                {
                    "type": "physical_health_issue",
                    "body_text": "My legs were swollen after trekking",
                    "parsed_data": {
                        "domain": "physical",
                        "issue_name": "Swollen legs",
                        "category": "Other",
                        "start_date": "2026-07-20",
                        "source_excerpt": "my legs were swollen after trekking",
                    },
                    "confidence": 0.9,
                },
                {
                    "type": "mental_health_issue",
                    "body_text": "I have been anxious all week",
                    "parsed_data": {
                        "domain": "mental",
                        "issue_name": "Anxiety",
                        "category": "Other",
                        "source_excerpt": "I have been anxious all week",
                    },
                    "confidence": 0.9,
                },
            ]
        }
    )

    # Two items in one engine response means the judge runs for intra-batch
    # dedupe; both items are genuinely distinct, so it returns no matches.
    judge_no_match = json.dumps({"decisions": [{"new_index": 0}, {"new_index": 1}]})

    with patch(
        "app.ai.llm.acompletion",
        side_effect=[
            _mock_llm_response(triage),
            _mock_llm_response(extracted),
            _mock_llm_response(judge_no_match),
        ],
    ):
        extracted_response = await client.post("/api/journal/2026-07-25/extract", headers=headers)

    assert extracted_response.status_code == 200
    assert await db.scalar(select(func.count()).select_from(HealthOccurrence)) == 2
    suggestions = (await client.get("/api/suggestions", headers=headers)).json()
    assert suggestions == []

    with patch(
        "app.ai.llm.acompletion",
        side_effect=[
            _mock_llm_response(triage),
            _mock_llm_response(extracted),
            _mock_llm_response(judge_no_match),
        ],
    ):
        await client.post("/api/journal/2026-07-25/extract", headers=headers)

    physical = await db.scalar(
        select(HealthOccurrence).join(HealthIssue).where(HealthIssue.domain == "physical")
    )
    assert physical.source_journal_id == journal.json()["input_source_id"]
    assert physical.source_suggestion_id is None
    assert physical.source_excerpt == "my legs were swollen after trekking"
    assert physical.start_date == date(2026, 7, 20)


async def test_journal_confirmation_keeps_category_missing_and_ignores_request_excerpt(client, db):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "health-journal-missing@e.com", "password": "p", "name": "Health"},
    )
    headers = {"Authorization": f"Bearer {registered.json()['token']}"}
    user_id = registered.json()["user"]["id"]
    issue = HealthIssue(
        user_id=user_id,
        domain="mental",
        display_name="Anxiety",
        normalized_name="anxiety",
        primary_category="Anxiety and stress",
    )
    source = InputSource(user_id=user_id, type="journal", content="Anxious", date=date(2026, 7, 25))
    db.add_all([issue, source])
    await db.flush()
    suggestion = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="mental_health_issue",
        body_text="Anxious",
        parsed_data={},
    )
    db.add(suggestion)
    await db.flush()

    response = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm",
        headers=headers,
        json={"domain": "mental", "issue_id": issue.id, "source_excerpt": "request fallback"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["occurrence"]["source_excerpt"] is None
