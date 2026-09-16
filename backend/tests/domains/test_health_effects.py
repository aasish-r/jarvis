"""Declared cache effects for health writes.

A health write must declare the ``health`` resource so the client can
reconcile the ``["health"]`` and ``["health-connect"]`` query caches without a
hand-written invalidation.
"""


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_create_occurrence_declares_health_effect(client):
    headers, _ = await _register(client, "health-effects@example.com")
    response = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "physical",
            "issue_name": "Headache",
            "category": "Pain",
            "start_date": "2026-07-20",
        },
    )
    assert response.status_code == 201, response.text
    effects = response.headers.get("x-data-effects", "").split(",")
    assert "health" in effects


async def test_resolve_issue_declares_health_effect(client):
    headers, _ = await _register(client, "health-effects-resolve@example.com")
    created = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "physical",
            "issue_name": "Migraine",
            "category": "Pain",
            "start_date": "2026-07-20",
        },
    )
    assert created.status_code == 201, created.text
    issue_id = created.json()["issue"]["id"]

    resolved = await client.post(f"/api/health/issues/{issue_id}/resolve", headers=headers)
    assert resolved.status_code == 200, resolved.text
    effects = resolved.headers.get("x-data-effects", "").split(",")
    assert "health" in effects
