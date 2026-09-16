import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_get_settings_creates_defaults(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["push_level"] == 3
    assert isinstance(data["enabled_widgets"], list)
    assert "yesterday" in data["enabled_widgets"]
    assert isinstance(data["rail_collapsed_by_page"], dict)


async def test_get_settings_idempotent(client, auth_headers):
    res1 = await client.get("/api/settings", headers=auth_headers)
    res2 = await client.get("/api/settings", headers=auth_headers)
    assert res1.json()["id"] == res2.json()["id"]


async def test_update_push_level(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 5},
    )
    assert res.status_code == 200
    assert res.json()["push_level"] == 5


async def test_update_settings_declares_settings_effect(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 4},
    )
    assert res.status_code == 200
    assert res.headers.get("x-data-effects") == "settings"


async def test_update_enabled_widgets(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"enabled_widgets": ["patterns", "momentum"]},
    )
    assert res.status_code == 200
    assert res.json()["enabled_widgets"] == ["patterns", "momentum"]


async def test_update_rail_collapsed(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"rail_collapsed_by_page": {"today": True, "journal": False}},
    )
    assert res.status_code == 200
    assert res.json()["rail_collapsed_by_page"]["today"] is True


async def test_partial_update_preserves_other_fields(client, auth_headers):
    await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 1},
    )
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"enabled_widgets": ["patterns"]},
    )
    assert res.json()["push_level"] == 1
    assert res.json()["enabled_widgets"] == ["patterns"]


async def test_push_level_validation(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 6},
    )
    assert res.status_code == 422


async def test_settings_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.patch("/api/settings", headers=h1, json={"push_level": 1})
    await client.patch("/api/settings", headers=h2, json={"push_level": 5})

    s1 = await client.get("/api/settings", headers=h1)
    s2 = await client.get("/api/settings", headers=h2)
    assert s1.json()["push_level"] == 1
    assert s2.json()["push_level"] == 5
