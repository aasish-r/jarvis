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
