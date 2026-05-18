import pytest

from app.domains.foods.models import FoodItem


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "f@e.com", "password": "p", "name": "F"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _seed_paneer(db, user_id=None, source="seed"):
    f = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3,
        fat_g_per_100g=21,
        source=source,
        confidence="high",
        created_by=user_id,
    )
    db.add(f)
    await db.flush()
    return f


async def test_search_finds_seed_row(client, auth_headers, db):
    await _seed_paneer(db)
    r = await client.get("/api/fitness/foods/search?q=paneer", headers=auth_headers)
    assert r.status_code == 200
    assert any(it["name"] == "paneer" for it in r.json()["items"])


async def test_search_user_row_ranks_first(client, auth_headers, db):
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    await _seed_paneer(db)
    await _seed_paneer(db, user_id=me, source="user")
    r = await client.get("/api/fitness/foods/search?q=paneer", headers=auth_headers)
    items = r.json()["items"]
    assert items[0]["source"] == "user"
    assert items[0]["created_by"] == me


async def test_search_limit_enforced(client, auth_headers, db):
    for i in range(15):
        f = FoodItem(
            name=f"paneer variant {i}",
            name_normalized=f"paneer variant {i}",
            aliases=[],
            kcal_per_100g=200,
            source="seed",
            confidence="high",
        )
        db.add(f)
    await db.flush()
    r = await client.get("/api/fitness/foods/search?q=paneer&limit=5", headers=auth_headers)
    assert len(r.json()["items"]) <= 5


async def test_user_correction_inserts_new_food(client, auth_headers, db):
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    payload = {
        "name": "cow milk",
        "kcal_per_100g": 42,
        "protein_g_per_100g": 3.4,
        "carbs_g_per_100g": 5.0,
        "fat_g_per_100g": 1.0,
        "fiber_g_per_100g": 0,
    }
    r = await client.post(
        "/api/fitness/foods/user-correction", json=payload, headers=auth_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "cow milk"
    assert body["kcal_per_100g"] == 42
    assert body["source"] == "user"
    assert body["created_by"] == me


async def test_user_correction_updates_existing_user_food(client, auth_headers, db):
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    first = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 67},
        headers=auth_headers,
    )
    second = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert first.status_code == 200
    assert second.status_code == 200
    # Same row updated, not duplicated
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["kcal_per_100g"] == 42
    assert second.json()["created_by"] == me


async def test_user_correction_does_not_overwrite_other_users_food(
    client, auth_headers, db
):
    # Seed a user-scoped food owned by a different user
    from app.core.models import User
    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_food = FoodItem(
        name="cow milk",
        name_normalized="cow milk",
        aliases=[],
        kcal_per_100g=99,
        source="user",
        confidence="high",
        created_by=other.id,
    )
    db.add(other_food)
    await db.flush()

    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["id"] != other_food.id
    # Other user's food unchanged
    await db.refresh(other_food)
    assert other_food.kcal_per_100g == 99


async def test_user_correction_requires_auth(client):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": 42},
    )
    assert r.status_code in (401, 403)


async def test_user_correction_rejects_negative_kcal(client, auth_headers):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "cow milk", "kcal_per_100g": -1},
        headers=auth_headers,
    )
    assert r.status_code == 422


async def test_user_correction_rejects_empty_name(client, auth_headers):
    r = await client.post(
        "/api/fitness/foods/user-correction",
        json={"name": "", "kcal_per_100g": 42},
        headers=auth_headers,
    )
    assert r.status_code == 422
