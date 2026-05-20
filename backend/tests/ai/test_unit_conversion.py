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
    # "scoop" is in _SERVING_SHAPED_UNITS, so falling back is meaningful
    assert to_grams(1, "scoop", None, fallback_serving_g=30) == 30


def test_unknown_unit_no_fallback_returns_none():
    assert to_grams(1, "scoop", None, fallback_serving_g=None) is None


def test_shape_agnostic_unit_does_not_use_serving_weight():
    """Regression: '10 sprays oil' was producing absurd kcal because spray was
    silently being multiplied by oil's 14g/serving fallback. Shape-agnostic
    units (spray, shot, splash, ...) must fail to None instead of making
    nonsense up. The LLM is responsible for supplying grams_per_unit when it
    uses such units."""
    assert to_grams(10, "spray", None, fallback_serving_g=14) is None
    assert to_grams(1, "shot", None, fallback_serving_g=14) is None
    assert to_grams(1, "splash", None, fallback_serving_g=14) is None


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
    """When no user conversion and no dict match, use fallback_serving_g
    for serving-shaped units."""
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


async def test_async_shape_agnostic_unit_ignores_serving_weight(db, sample_user):
    """Regression: '10 sprays oil' produced 1237 kcal because spray was
    silently multiplied by oil's 14g/serving. Shape-agnostic units must NOT
    fall back to serving_weight_g — they must fail to None unless the LLM
    supplied grams_per_unit."""
    grams, from_user = await to_grams_async(
        qty=10,
        unit="spray",
        food_name="oil",
        db=db,
        user_id=sample_user.id,
        fallback_serving_g=14.0,  # oil's serving_weight_g
    )
    assert grams is None
    assert from_user is False


async def test_async_uses_llm_grams_per_unit_for_novel_units(db, sample_user):
    """When the LLM provides grams_per_unit for an unusual unit, use it."""
    grams, from_user = await to_grams_async(
        qty=10,
        unit="spray",
        food_name="oil",
        db=db,
        user_id=sample_user.id,
        fallback_serving_g=14.0,
        llm_grams_per_unit=0.25,  # 1 spray of oil ≈ 0.25g
    )
    assert grams == pytest.approx(2.5)
    assert from_user is False


async def test_async_user_conversion_beats_llm_grams_per_unit(db, sample_user):
    """User's saved conversion takes precedence over LLM's per-call estimate."""
    conv = UnitConversion(
        user_id=sample_user.id,
        food_name="oil",
        food_name_normalized="oil",
        unit="spray",
        grams_per_unit=0.3,
    )
    db.add(conv)
    await db.flush()

    grams, from_user = await to_grams_async(
        qty=10,
        unit="spray",
        food_name="oil",
        db=db,
        user_id=sample_user.id,
        llm_grams_per_unit=0.25,
    )
    assert grams == pytest.approx(3.0)  # user's 0.3, not LLM's 0.25
    assert from_user is True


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


async def test_async_piece_unknown_food_no_serving_weight_fails_loud(db, sample_user):
    """`2 piece` of an LLM-fabricated food with serving_weight_g=None must
    fail loud (return None) — this is what flips the meal into bell-review
    instead of silently inheriting the old 100g default that produced the
    `2 chapati = 200g = 550 kcal` prod bug (2026-05-20)."""
    grams, from_user = await to_grams_async(
        qty=2,
        unit="piece",
        food_name="some new food",
        db=db,
        user_id=sample_user.id,
        food_hint=None,  # LLM didn't supply a hint that matches the dict
        fallback_serving_g=None,  # food row has no serving weight
    )
    assert grams is None
    assert from_user is False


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
