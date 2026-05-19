import pytest

from app.domains.foods.models import UnitConversion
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
    await upsert_unit_conversion(
        db, sample_user.id, "olive oil", "tbsp", qty=1, grams_total=14
    )
    results = await list_unit_conversions(db, sample_user.id, "cooking oil spray")
    assert len(results) == 2
    assert all(r.food_name_normalized == normalize("cooking oil spray") for r in results)


async def test_unit_conversion_model_columns(db, sample_user):
    """Test 5: UnitConversion model has all expected columns."""
    result = await upsert_unit_conversion(
        db, sample_user.id, "honey", "tsp", qty=1, grams_total=7
    )
    assert hasattr(result, "id")
    assert hasattr(result, "user_id")
    assert hasattr(result, "food_name")
    assert hasattr(result, "food_name_normalized")
    assert hasattr(result, "unit")
    assert hasattr(result, "grams_per_unit")
    assert hasattr(result, "created_at")
    assert hasattr(result, "updated_at")
