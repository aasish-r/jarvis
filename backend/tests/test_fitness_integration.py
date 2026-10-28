"""Final integration smoke test — full fitness API surface."""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "i@e.com", "password": "p", "name": "I"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_full_api_surface_is_routed(client, auth_headers):
    """Each endpoint per spec §4 returns a non-404 status with valid auth."""
    routes = [
        ("GET", "/api/profile", None),
        ("GET", "/api/fitness/dashboard?date=2026-05-15", None),
        ("GET", "/api/fitness/weight?window=30d", None),
        ("GET", "/api/fitness/kcal?window=7d", None),
        ("GET", "/api/fitness/workouts/heatmap?weeks=12", None),
        ("GET", "/api/fitness/milestones?limit=20", None),
        ("GET", "/api/fitness/meals?date=2026-05-15", None),
        ("GET", "/api/fitness/foods/search?q=paneer", None),
    ]
    for method, url, _ in routes:
        r = await client.request(method, url, headers=auth_headers)
        assert r.status_code != 404, f"{method} {url} not registered"


async def test_capture_with_disabled_llm_returns_500(client, auth_headers):
    with patch(
        "app.domains.fitness.capture.extract_items",
        AsyncMock(side_effect=RuntimeError("no key")),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "x", "source_type": "fitness_page"},
        )
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"
