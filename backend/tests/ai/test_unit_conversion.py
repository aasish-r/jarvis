import pytest

from app.ai.unit_conversion import to_grams, to_grams_async
from app.domains.foods.models import UnitConversion


@pytest.mark.parametrize(
    "qty,unit,hint,expected",
    [
        (200, "g", None, 200),
        (250, "ml", None, 250),
        (1, "tbsp", "oil", 14),
        (1, "tbsp", None, 15),
        (2, "tsp", None, 10),
        (1, "cup", "rice_cooked", 195),
        (1, "cup", "dal_cooked", 200),
        (0.5, "cup", None, 120),
        (1, "bowl", None, 250),
        (1, "piece", "onion", 110),
        (2, "piece", "tomato", 180),
        (1, "piece", "egg", 50),
        (3, "piece", "roti", 120),
        (2, "slice", "bread", 56),
    ],
)
def test_known_conversions(qty, unit, hint, expected):
    assert to_grams(qty, unit, hint, fallback_serving_g=None) == expected


def test_unknown_unit_falls_back_to_serving_weight():
    assert to_grams(1, "scoop", None, fallback_serving_g=30) == 30


def test_unknown_unit_no_fallback_returns_none():
    assert to_grams(1, "scoop", None, fallback_serving_g=None) is None


# --- Async to_grams_async tests ---


async def test_async_user_conversion_takes_priority(db, sample_user):
    """When user has saved a UnitConversion, to_grams_async uses it."""
    conv = UnitConversion(
        user_id=sample_user.id,
        food_name="cooking oil spray",
        food_name_normalized="cooking oil spray",
        unit="spray",
        grams_per_unit=0.5,
    )
    db.add(conv)
    await db.flush()

    grams, from_user = await to_grams_async(
        qty=2,
        unit="spray",
        food_name="cooking oil spray",
        db=db,
        user_id=sample_user.id,
    )
    assert grams == pytest.approx(1.0)
    assert from_user is True


async def test_async_falls_back_to_hardcoded_dict(db, sample_user):
    """When no user conversion exists, falls back to UNIT_TO_GRAMS dict."""
    grams, from_user = await to_grams_async(
        qty=1,
        unit="tbsp",
        food_name="butter",
        db=db,
        user_id=sample_user.id,
    )
    assert grams == pytest.approx(15.0)
    assert from_user is False


async def test_async_falls_back_to_fallback_serving_g(db, sample_user):
    """When no user conversion and no dict match, use fallback_serving_g."""
    grams, from_user = await to_grams_async(
        qty=2,
        unit="scoop",
        food_name="protein powder",
        db=db,
        user_id=sample_user.id,
        fallback_serving_g=30.0,
    )
    assert grams == pytest.approx(60.0)
    assert from_user is False


async def test_async_returns_none_when_all_fail(db, sample_user):
    """When no user conversion, no dict, and no fallback_serving_g, returns (None, False)."""
    grams, from_user = await to_grams_async(
        qty=1,
        unit="splash",
        food_name="unknown thing",
        db=db,
        user_id=sample_user.id,
    )
    assert grams is None
    assert from_user is False


async def test_async_normalization_matches_stored(db, sample_user):
    """food_name normalization allows matching 'Cooking Oil Spray' to stored 'cooking oil spray'."""
    conv = UnitConversion(
        user_id=sample_user.id,
        food_name="cooking oil spray",
        food_name_normalized="cooking oil spray",
        unit="spray",
        grams_per_unit=0.5,
    )
    db.add(conv)
    await db.flush()

    grams, from_user = await to_grams_async(
        qty=10,
        unit="spray",
        food_name="Cooking Oil Spray",
        db=db,
        user_id=sample_user.id,
    )
    assert grams == pytest.approx(5.0)
    assert from_user is True


async def test_async_food_hint_used_for_hardcoded_lookup(db, sample_user):
    """food_hint is passed through to the hardcoded dict lookup."""
    grams, from_user = await to_grams_async(
        qty=1,
        unit="tbsp",
        food_name="olive oil",
        db=db,
        user_id=sample_user.id,
        food_hint="oil",
    )
    # tbsp + oil hint -> 14g per tbsp
    assert grams == pytest.approx(14.0)
    assert from_user is False
