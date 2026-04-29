import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_meal_log(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "breakfast",
            "description": "Oatmeal",
            "calories": 300,
        },
    )
    assert res.status_code == 200
    assert res.json()["description"] == "Oatmeal"


async def test_cheat_meal_flag(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "dinner",
            "description": "Pizza",
            "is_cheat_meal": True,
        },
    )
    assert res.json()["is_cheat_meal"] is True


async def test_list_nutrition(client, auth_headers):
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "lunch",
            "description": "Salad",
        },
    )
    res = await client.get("/api/nutrition/logs", headers=auth_headers)
    assert len(res.json()) == 1


async def test_update_nutrition_confirm(client, auth_headers):
    c = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "lunch",
            "description": "Salad",
        },
    )
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/nutrition/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_nutrition_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/nutrition/logs",
        headers=h1,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "A"},
    )
    await client.post(
        "/api/nutrition/logs",
        headers=h2,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "B"},
    )
    assert len((await client.get("/api/nutrition/logs", headers=h1)).json()) == 1
    assert len((await client.get("/api/nutrition/logs", headers=h2)).json()) == 1
