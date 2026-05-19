import pytest

from app.domains.foods.service import list_unit_conversions, normalize, upsert_unit_conversion


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "uc@e.com", "password": "p", "name": "UC"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


# --- Service layer tests (Task 1) ---


async def test_upsert_unit_conversion_creates_new(db, sample_user):
    """Test 1: upsert creates a new row when no existing conversion."""
    result = await upsert_unit_conversion(
        db, sample_user.id, "cooking oil spray", "spray", qty=10, grams_total=5
    )
    assert result.id is not None
    assert result.food_name == "cooking oil spray"
    assert result.food_name_normalized == normalize("cooking oil spray")
    assert result.unit == "spray"
    assert result.grams_per_unit == pytest.approx(0.5)
    assert result.user_id == sample_user.id


async def test_upsert_unit_conversion_updates_existing(db, sample_user):
    """Test 2: upsert updates grams_per_unit when row already exists."""
    first = await upsert_unit_conversion(
        db, sample_user.id, "olive oil", "tbsp", qty=1, grams_total=14
    )
    second = await upsert_unit_conversion(
        db, sample_user.id, "olive oil", "tbsp", qty=1, grams_total=13
    )
    assert first.id == second.id
    assert second.grams_per_unit == pytest.approx(13.0)


async def test_upsert_unit_conversion_extrapolates_per_unit(db, sample_user):
    """Test 3: extrapolates per-unit from bulk qty (10 sprays = 5g -> 0.5g/spray)."""
    result = await upsert_unit_conversion(
        db, sample_user.id, "pam spray", "spray", qty=10, grams_total=5
    )
    assert result.grams_per_unit == pytest.approx(0.5)


async def test_list_unit_conversions_filters_by_user_and_food(db, sample_user):
    """Test 4: list returns only rows for given user_id and food_name_normalized."""
    await upsert_unit_conversion(
        db, sample_user.id, "cooking oil spray", "spray", qty=10, grams_total=5
    )
    await upsert_unit_conversion(
        db, sample_user.id, "cooking oil spray", "tbsp", qty=1, grams_total=14
    )
    await upsert_unit_conversion(db, sample_user.id, "olive oil", "tbsp", qty=1, grams_total=14)
    results = await list_unit_conversions(db, sample_user.id, "cooking oil spray")
    assert len(results) == 2
    assert all(r.food_name_normalized == normalize("cooking oil spray") for r in results)


async def test_unit_conversion_model_columns(db, sample_user):
    """Test 5: UnitConversion model has all expected columns."""
    result = await upsert_unit_conversion(db, sample_user.id, "honey", "tsp", qty=1, grams_total=7)
    assert hasattr(result, "id")
    assert hasattr(result, "user_id")
    assert hasattr(result, "food_name")
    assert hasattr(result, "food_name_normalized")
    assert hasattr(result, "unit")
    assert hasattr(result, "grams_per_unit")
    assert hasattr(result, "created_at")
    assert hasattr(result, "updated_at")


# --- API integration tests (Task 2) ---


async def test_create_unit_conversion_via_api(client, auth_headers):
    """POST with bulk qty returns extrapolated grams_per_unit."""
    payload = {"food_name": "cooking oil spray", "unit": "spray", "qty": 10, "grams_total": 5}
    r = await client.post("/api/fitness/foods/unit-conversions", json=payload, headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["food_name"] == "cooking oil spray"
    assert body["unit"] == "spray"
    assert body["grams_per_unit"] == pytest.approx(0.5)
    assert "id" in body
    assert "created_at" in body
    assert "updated_at" in body


async def test_create_unit_conversion_extrapolates_single(client, auth_headers):
    """POST with qty=1 returns grams_per_unit equal to grams_total."""
    payload = {"food_name": "pam spray", "unit": "spray", "qty": 1, "grams_total": 0.5}
    r = await client.post("/api/fitness/foods/unit-conversions", json=payload, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["grams_per_unit"] == pytest.approx(0.5)


async def test_list_unit_conversions_via_api(client, auth_headers):
    """After creating 2 conversions for same food (different units), GET returns both."""
    await client.post(
        "/api/fitness/foods/unit-conversions",
        json={"food_name": "olive oil", "unit": "tbsp", "qty": 1, "grams_total": 14},
        headers=auth_headers,
    )
    await client.post(
        "/api/fitness/foods/unit-conversions",
        json={"food_name": "olive oil", "unit": "tsp", "qty": 1, "grams_total": 5},
        headers=auth_headers,
    )
    r = await client.get(
        "/api/fitness/foods/unit-conversions?food_name=olive oil", headers=auth_headers
    )
    assert r.status_code == 200
    conversions = r.json()["conversions"]
    assert len(conversions) == 2
    units = {c["unit"] for c in conversions}
    assert units == {"tbsp", "tsp"}


async def test_upsert_unit_conversion_updates_existing_via_api(client, auth_headers):
    """POST same food+unit twice with different grams_total updates the row."""
    payload1 = {"food_name": "honey", "unit": "tsp", "qty": 1, "grams_total": 7}
    payload2 = {"food_name": "honey", "unit": "tsp", "qty": 1, "grams_total": 8}
    r1 = await client.post(
        "/api/fitness/foods/unit-conversions", json=payload1, headers=auth_headers
    )
    r2 = await client.post(
        "/api/fitness/foods/unit-conversions", json=payload2, headers=auth_headers
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert r2.json()["grams_per_unit"] == pytest.approx(8.0)


async def test_unit_conversion_requires_auth(client):
    """POST without auth header returns 401/403."""
    payload = {"food_name": "honey", "unit": "tsp", "qty": 1, "grams_total": 7}
    r = await client.post("/api/fitness/foods/unit-conversions", json=payload)
    assert r.status_code in (401, 403)


async def test_unit_conversion_rejects_zero_qty(client, auth_headers):
    """POST with qty=0 returns 422."""
    payload = {"food_name": "honey", "unit": "tsp", "qty": 0, "grams_total": 7}
    r = await client.post("/api/fitness/foods/unit-conversions", json=payload, headers=auth_headers)
    assert r.status_code == 422


async def test_unit_conversion_user_isolation(client):
    """User A's conversions not visible to User B."""
    # Register user A
    res_a = await client.post(
        "/api/auth/register", json={"email": "a@e.com", "password": "p", "name": "A"}
    )
    headers_a = {"Authorization": f"Bearer {res_a.json()['token']}"}

    # Register user B
    res_b = await client.post(
        "/api/auth/register", json={"email": "b@e.com", "password": "p", "name": "B"}
    )
    headers_b = {"Authorization": f"Bearer {res_b.json()['token']}"}

    # User A creates a conversion
    await client.post(
        "/api/fitness/foods/unit-conversions",
        json={"food_name": "butter", "unit": "tbsp", "qty": 1, "grams_total": 14},
        headers=headers_a,
    )

    # User B should not see user A's conversions
    r = await client.get("/api/fitness/foods/unit-conversions?food_name=butter", headers=headers_b)
    assert r.status_code == 200
    assert len(r.json()["conversions"]) == 0

    # User A sees their own
    r = await client.get("/api/fitness/foods/unit-conversions?food_name=butter", headers=headers_a)
    assert r.status_code == 200
    assert len(r.json()["conversions"]) == 1
