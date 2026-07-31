import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_live_today_narration_route_is_removed(client, auth_headers):
    response = await client.get("/api/narration/today", headers=auth_headers)

    assert response.status_code == 404
