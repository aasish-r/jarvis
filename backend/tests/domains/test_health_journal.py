from datetime import date
from unittest.mock import AsyncMock

from app.core.models import InputSource
from app.domains.health.models import HealthIssue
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
