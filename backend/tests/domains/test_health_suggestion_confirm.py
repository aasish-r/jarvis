"""Health suggestion confirmation is a one-shot materialization.

``POST /api/health/suggestions/{id}/confirm`` used to materialize regardless of
the suggestion's status, while the generic approve route 409s a resolved row.
An occurrence created by the generic path carries no ``source_suggestion_id``
(that dedupe key is only set by this route), so a confirm after a generic
approve added a second occurrence for the same suggestion. The confirm route
now matches the generic contract: only a pending suggestion materializes, and
anything else is ``409 {"error": "already_resolved"}`` with no write.
"""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.models import InputSource
from app.domains.health.models import HealthOccurrence
from app.domains.suggestions.models import Suggestion


async def _register(client, email: str = "health-confirm@example.com") -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": "Health"},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _pending_health_suggestion(
    db, user_id: str, *, status: str = "pending", parsed_data: dict | None = None
) -> Suggestion:
    source = InputSource(
        user_id=user_id,
        type="journal",
        content="I have been anxious all week",
        date=date(2026, 7, 25),
    )
    db.add(source)
    await db.flush()
    suggestion = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="mental_health_issue",
        body_text="I have been anxious all week",
        status=status,
        parsed_data=parsed_data
        if parsed_data is not None
        else {"domain": "mental", "issue_name": "Anxiety", "source_excerpt": "anxious"},
    )
    db.add(suggestion)
    await db.flush()
    return suggestion


async def _occurrence_count(db, user_id: str) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(HealthOccurrence)
            .where(HealthOccurrence.user_id == user_id)
        )
    ) or 0


async def test_confirm_twice_is_409_and_materializes_one_occurrence(client, db):
    headers, user_id = await _register(client)
    suggestion = await _pending_health_suggestion(db, user_id)
    payload = {"domain": "mental", "issue_name": "Anxiety"}

    first = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm", headers=headers, json=payload
    )
    assert first.status_code == 200, first.text
    # The successful confirm contract is unchanged: the occurrence is returned.
    occurrence = first.json()["occurrence"]
    assert occurrence["id"]
    assert occurrence["start_date"] == "2026-07-25"
    assert await _occurrence_count(db, user_id) == 1

    second = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm", headers=headers, json=payload
    )

    assert second.status_code == 409, second.text
    assert second.json()["error"] == "already_resolved"
    assert await _occurrence_count(db, user_id) == 1
    await db.refresh(suggestion)
    assert suggestion.status == "approved"


async def test_generic_approve_then_confirm_is_409_and_keeps_one_occurrence(client, db):
    headers, user_id = await _register(client, "health-confirm-generic@example.com")
    suggestion = await _pending_health_suggestion(db, user_id)

    approved = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)

    assert approved.status_code == 200, approved.text
    # The generic materializer creates the occurrence without the confirm route's
    # ``source_suggestion_id`` dedupe key, so only the pending guard stops a
    # second one.
    generic_occurrence = (
        await db.execute(select(HealthOccurrence).where(HealthOccurrence.user_id == user_id))
    ).scalar_one()
    assert generic_occurrence.source_suggestion_id is None

    confirmed = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm",
        headers=headers,
        json={"domain": "mental", "issue_name": "Anxiety"},
    )

    assert confirmed.status_code == 409, confirmed.text
    assert confirmed.json()["error"] == "already_resolved"
    assert await _occurrence_count(db, user_id) == 1


async def test_confirm_route_refuses_dismissed_suggestion(client, db):
    headers, user_id = await _register(client, "health-confirm-dismissed@example.com")
    suggestion = await _pending_health_suggestion(db, user_id, status="dismissed")

    response = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm",
        headers=headers,
        json={"domain": "mental", "issue_name": "Anxiety"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"] == "already_resolved"
    assert await _occurrence_count(db, user_id) == 0


async def test_confirm_service_refuses_non_pending_suggestion(db, sample_user):
    """The service seam, not just the route, refuses a resolved row."""
    from app.domains.health.journal import (
        HealthSuggestionAlreadyResolvedError,
        confirm_health_suggestion,
    )
    from app.domains.health.schemas import HealthSuggestionConfirmRequest

    suggestion = await _pending_health_suggestion(db, sample_user.id, status="approved")

    with pytest.raises(HealthSuggestionAlreadyResolvedError):
        await confirm_health_suggestion(
            db,
            sample_user.id,
            suggestion.id,
            HealthSuggestionConfirmRequest(domain="mental", issue_name="Anxiety"),
        )

    assert await _occurrence_count(db, sample_user.id) == 0
