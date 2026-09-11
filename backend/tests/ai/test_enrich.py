import pytest

from app.ai.enrich import enrich_meal_extractions, is_low_quality_meal_extraction
from app.ai.schemas import ExtractedItem
from app.domains.foods.models import FoodItem, UnitConversion


def test_is_low_quality_meal_missing_meal_type():
    assert is_low_quality_meal_extraction({"meal_type": None, "ingredients": []}) is True
    assert is_low_quality_meal_extraction({"meal_type": "", "ingredients": [{"x": 1}]}) is True


def test_is_low_quality_meal_empty_ingredients():
    assert is_low_quality_meal_extraction({"meal_type": "lunch", "ingredients": []}) is True


def test_is_low_quality_meal_zero_kcal_after_enrichment():
    pd = {
        "meal_type": "snack",
        "ingredients": [{"name": "xyz", "qty": 1, "unit": "piece"}],
        "total_kcal": 0,
    }
    assert is_low_quality_meal_extraction(pd) is True
    pd["total_kcal"] = None
    assert is_low_quality_meal_extraction(pd) is True


def test_is_low_quality_meal_full_passes_gate():
    pd = {
        "meal_type": "lunch",
        "ingredients": [{"name": "paneer", "qty": 200, "unit": "g"}],
        "total_kcal": 592.0,
    }
    assert is_low_quality_meal_extraction(pd) is False


def test_is_low_quality_meal_partial_unresolved_ingredient_fails():
    """If any individual ingredient came back unresolved after enrichment,
    don't auto-commit even if total_kcal is non-zero — the total is wrong."""
    pd = {
        "meal_type": "breakfast",
        "ingredients": [
            {
                "name": "curd rice",
                "qty": 1,
                "unit": "bowl",
                "kcal": 325,
                "source": "local",
                "kcal_source": "computed",
            },
            {
                "name": "oil",
                "qty": 10,
                "unit": "spray",
                "kcal": 0,
                "source": "unresolved",
                "kcal_source": "computed",
            },
        ],
        "total_kcal": 325,
    }
    assert is_low_quality_meal_extraction(pd) is True


def test_is_low_quality_meal_partial_zero_kcal_computed_fails():
    """A computed-source ingredient with kcal=0 means unit conversion failed
    (e.g. spray on oil with no grams_per_unit) — fail loud, route to bell."""
    pd = {
        "meal_type": "breakfast",
        "ingredients": [
            {
                "name": "curd",
                "qty": 300,
                "unit": "g",
                "kcal": 180,
                "source": "local",
                "kcal_source": "computed",
            },
            {
                "name": "oil",
                "qty": 10,
                "unit": "spray",
                "kcal": 0,
                "source": "local",
                "kcal_source": "computed",
            },
        ],
        "total_kcal": 180,
    }
    assert is_low_quality_meal_extraction(pd) is True


def test_is_low_quality_meal_user_declared_zero_passes():
    """User-declared kcal of 0 (e.g. 'had a 0 cal drink') is intentional —
    don't gate on it."""
    pd = {
        "meal_type": "snack",
        "ingredients": [
            {
                "name": "diet coke",
                "qty": 1,
                "unit": "can",
                "kcal": 0,
                "source": "local",
                "kcal_source": "user_declared",
            },
            {
                "name": "almonds",
                "qty": 28,
                "unit": "g",
                "kcal": 162,
                "source": "local",
                "kcal_source": "computed",
            },
        ],
        "total_kcal": 162,
    }
    assert is_low_quality_meal_extraction(pd) is False


def test_is_low_quality_meal_pre_enrichment_with_ingredients_passes():
    """Before enrichment, total_kcal is absent — that alone shouldn't trigger
    the gate (a fully-enriched downstream caller might still compute calories
    later)."""
    pd = {
        "meal_type": "lunch",
        "ingredients": [{"name": "paneer", "qty": 200, "unit": "g"}],
    }
    assert is_low_quality_meal_extraction(pd) is False


async def test_enrich_fills_macros_and_totals(db, sample_user):
    food = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3.5,
        fat_g_per_100g=21,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="200g paneer",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "paneer",
            "ingredients": [{"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"}],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    assert pd["total_kcal"] == pytest.approx(592, abs=1)
    ing = pd["ingredients"][0]
    assert ing["grams_equivalent"] == 200
    assert ing["source"] == "seed"


async def test_enrich_flags_unresolved(db, sample_user):
    item = ExtractedItem(
        type="meal",
        body_text="xyz",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "xyz",
            "ingredients": [
                {"raw_text": "1 xyz", "name": "xyz_unknown", "qty": 1, "unit": "piece"}
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    assert pd["resolution_issues"]
    assert pd["ingredients"][0]["source"] == "unresolved"


async def test_enrich_user_declared_kcal_with_food_match_back_scales_macros(db, sample_user):
    """When user declares kcal and food resolves, macros scale from per-100g ratio."""
    food = FoodItem(
        name="chips",
        name_normalized="chips",
        aliases=[],
        kcal_per_100g=540,
        protein_g_per_100g=7,
        carbs_g_per_100g=50,
        fat_g_per_100g=35,
        fiber_g_per_100g=4,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # User-declared kcal is authoritative
    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    # Macros scaled from per-100g: ratio = 300/540 ≈ 0.5556
    # protein: 7 * 0.5556 ≈ 3.9; carbs: 50 * 0.5556 ≈ 27.8; fat: 35 * 0.5556 ≈ 19.4
    assert ing["protein_g"] == pytest.approx(3.9, abs=0.2)
    assert ing["carbs_g"] == pytest.approx(27.8, abs=0.5)
    assert ing["fat_g"] == pytest.approx(19.4, abs=0.5)
    assert ing["kcal_source"] == "user_declared"
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)


async def test_enrich_user_declared_kcal_with_no_food_match_uses_kcal_only(db, sample_user):
    """When user declares kcal and food does NOT resolve, kcal stands alone, macros are 0."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal mystery_food",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "mystery",
            "ingredients": [
                {
                    "raw_text": "300 cal mystery_food",
                    "name": "mystery_food_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    assert ing["protein_g"] == 0
    assert ing["carbs_g"] == 0
    assert ing["fat_g"] == 0
    assert ing["fiber_g"] is None
    assert ing["kcal_source"] == "user_declared"
    # total_kcal must include user-declared even when source is unresolved
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)


async def test_enrich_compound_user_declared_kcal_sums_total(db, sample_user):
    """'Had 300 cal chips and 200 cal soda' → total_kcal=500."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips and 200 cal soda",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips and soda",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                },
                {
                    "raw_text": "200 cal soda",
                    "name": "soda_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 200,
                },
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] == pytest.approx(500, abs=0.5)
    assert len(pd["ingredients"]) == 2
    assert all(i["kcal_source"] == "user_declared" for i in pd["ingredients"])


async def test_enrich_meal_kcal_user_declared_scales_ingredient_macros(db, sample_user):
    """'290 cal of salad with paneer, sweet corn, broccoli': total_kcal=290 and
    each ingredient's kcal/macros scale proportionally so the sum matches —
    prevents the prod 2026-05-20 bug where a phantom 'salad' parent + 3 children
    summed to 714 kcal for what the user said was a 290 cal meal."""
    paneer = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3.5,
        fat_g_per_100g=21,
        source="seed",
        confidence="high",
    )
    corn = FoodItem(
        name="sweet corn",
        name_normalized="sweet corn",
        aliases=[],
        kcal_per_100g=96,
        protein_g_per_100g=3.4,
        carbs_g_per_100g=21,
        fat_g_per_100g=1.5,
        source="seed",
        confidence="high",
    )
    broccoli = FoodItem(
        name="broccoli",
        name_normalized="broccoli",
        aliases=[],
        kcal_per_100g=35,
        protein_g_per_100g=2.4,
        carbs_g_per_100g=7.2,
        fat_g_per_100g=0.4,
        source="seed",
        confidence="high",
    )
    db.add_all([paneer, corn, broccoli])
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="290 cal of salad with paneer, sweet corn, broccoli",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "salad with paneer, sweet corn, broccoli",
            "meal_kcal_user_declared": 290,
            "ingredients": [
                {"raw_text": "paneer", "name": "paneer", "qty": 1, "unit": "serving"},
                {"raw_text": "sweet corn", "name": "sweet corn", "qty": 1, "unit": "serving"},
                {"raw_text": "broccoli", "name": "broccoli", "qty": 1, "unit": "serving"},
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] == pytest.approx(290, abs=1)
    # Per-ingredient kcals must sum to roughly 290 (within rounding)
    ing_sum = sum(i["kcal"] for i in pd["ingredients"])
    assert ing_sum == pytest.approx(290, abs=2)
    # All ingredients are tagged as scaled by meal-level user-declared
    assert all(i["kcal_source"] == "meal_user_declared" for i in pd["ingredients"])


async def test_enrich_meal_kcal_user_declared_with_unresolved_components(db, sample_user):
    """When meal kcal is declared but components don't resolve, total still
    honors the user's stated kcal (spread evenly), not 0."""
    item = ExtractedItem(
        type="meal",
        body_text="290 cal of salad with mystery_a, mystery_b",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "mystery salad",
            "meal_kcal_user_declared": 290,
            "ingredients": [
                {"raw_text": "mystery_a", "name": "mystery_a_xyz", "qty": 1, "unit": "serving"},
                {"raw_text": "mystery_b", "name": "mystery_b_xyz", "qty": 1, "unit": "serving"},
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] == pytest.approx(290, abs=1)
    assert all(i["kcal"] == pytest.approx(145, abs=1) for i in pd["ingredients"])
    assert all(i["kcal_source"] == "meal_user_declared" for i in pd["ingredients"])


async def test_enrich_ingredient_kcal_user_declared_overrides_meal_kcal(db, sample_user):
    """If the user states BOTH meal-level and ingredient-level kcal, the
    ingredient-level values win — meal scaling does not overwrite them."""
    item = ExtractedItem(
        type="meal",
        body_text="500 cal meal: 300 cal chips and 200 cal soda",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips and soda",
            "meal_kcal_user_declared": 9999,  # absurd value to verify it's ignored
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                },
                {
                    "raw_text": "200 cal soda",
                    "name": "soda_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 200,
                },
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    assert pd["total_kcal"] == pytest.approx(500, abs=0.5)
    assert all(i["kcal_source"] == "user_declared" for i in pd["ingredients"])


async def test_enrich_user_unit_conversion_gives_high_confidence(db, sample_user):
    """When user has a saved UnitConversion, enrichment uses it and sets confidence='high'."""
    # Create a food item for calorie computation
    food = FoodItem(
        name="cooking oil spray",
        name_normalized="cooking oil spray",
        aliases=[],
        kcal_per_100g=884,
        protein_g_per_100g=0,
        carbs_g_per_100g=0,
        fat_g_per_100g=100,
        source="seed",
        confidence="high",
    )
    db.add(food)
    # Create user's saved unit conversion: 1 spray = 0.5g
    conv = UnitConversion(
        user_id=sample_user.id,
        food_name="cooking oil spray",
        food_name_normalized="cooking oil spray",
        unit="spray",
        grams_per_unit=0.5,
    )
    db.add(conv)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="2 sprays cooking oil spray",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "cooking oil",
            "ingredients": [
                {
                    "raw_text": "2 sprays cooking oil spray",
                    "name": "cooking oil spray",
                    "qty": 2,
                    "unit": "spray",
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # 2 sprays * 0.5g/spray = 1.0g
    assert ing["grams_equivalent"] == pytest.approx(1.0)
    # User-saved conversion should yield high confidence
    assert ing["confidence"] == "high"


async def test_enrich_user_food_item_gives_high_confidence(db, sample_user):
    """When food resolves from user-created FoodItem, confidence is 'high'."""
    food = FoodItem(
        name="custom butter",
        name_normalized="custom butter",
        aliases=[],
        kcal_per_100g=717,
        protein_g_per_100g=0.9,
        carbs_g_per_100g=0.1,
        fat_g_per_100g=81,
        source="user",
        confidence="high",
        created_by=sample_user.id,
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="200g custom butter",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "custom butter",
            "ingredients": [
                {
                    "raw_text": "200g custom butter",
                    "name": "custom butter",
                    "qty": 200,
                    "unit": "g",
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["confidence"] == "high"
    assert ing["source"] == "user"


async def test_enrich_unresolved_food_gives_low_confidence(db, sample_user):
    """When food is completely unresolved, confidence is 'low'."""
    item = ExtractedItem(
        type="meal",
        body_text="1 serving unknown_xyz",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "unknown",
            "ingredients": [
                {
                    "raw_text": "1 serving unknown_xyz",
                    "name": "unknown_xyz_food",
                    "qty": 1,
                    "unit": "serving",
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["confidence"] == "low"
    assert ing["source"] == "unresolved"


# --- Phase 4 portion-math tests (SPEC-3 cardinal acceptance + SPEC-4 fail-loud) ---


def _seed_salad_foods(db):
    """Seed FoodItem rows for the cardinal salad-of-paneer test (no flush)."""
    foods = [
        FoodItem(
            name="paneer",
            name_normalized="paneer",
            aliases=[],
            kcal_per_100g=265,
            protein_g_per_100g=18,
            carbs_g_per_100g=1.2,
            fat_g_per_100g=21,
            source="seed",
            confidence="high",
        ),
        FoodItem(
            name="sweet corn",
            name_normalized="sweet corn",
            aliases=[],
            kcal_per_100g=86,
            protein_g_per_100g=3.2,
            carbs_g_per_100g=19,
            fat_g_per_100g=1.2,
            source="seed",
            confidence="high",
        ),
        FoodItem(
            name="broccoli",
            name_normalized="broccoli",
            aliases=[],
            kcal_per_100g=34,
            protein_g_per_100g=2.8,
            carbs_g_per_100g=7,
            fat_g_per_100g=0.4,
            source="seed",
            confidence="high",
        ),
        FoodItem(
            name="oil",
            name_normalized="oil",
            aliases=[],
            kcal_per_100g=884,
            protein_g_per_100g=0,
            carbs_g_per_100g=0,
            fat_g_per_100g=100,
            source="seed",
            confidence="high",
        ),
    ]
    for f in foods:
        db.add(f)


def _salad_parsed_data(consumed_g=None, consumed_fraction=None):
    """The cardinal SPEC-3 salad: 200g paneer, 200g sweet corn, 100g broccoli, 6 sprays oil."""
    pd = {
        "meal_type": "lunch",
        "meal_name": "salad",
        "ingredients": [
            {"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"},
            {"raw_text": "200g sweet corn", "name": "sweet corn", "qty": 200, "unit": "g"},
            {"raw_text": "100g broccoli", "name": "broccoli", "qty": 100, "unit": "g"},
            {
                "raw_text": "6 sprays oil",
                "name": "oil",
                "qty": 6,
                "unit": "spray",
                "grams_per_unit": 0.5,
            },
        ],
        "is_cheat_meal": False,
    }
    if consumed_g is not None:
        pd["consumed_g"] = consumed_g
    if consumed_fraction is not None:
        pd["consumed_fraction"] = consumed_fraction
    return pd


async def test_enrich_scales_kcal_for_portioned_salad(db, sample_user):
    """SPEC-3 cardinal acceptance: 'made salad … had 250g of this salad' scales correctly."""
    _seed_salad_foods(db)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="made salad with 200g paneer, 200g sweet corn, 100g broccoli and 6 sprays oil. Had 250g of this salad",
        parsed_data=_salad_parsed_data(consumed_g=250),
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    # Sum of grams_equivalent: 200 + 200 + 100 + (6 * 0.5) = 503g
    assert pd["prepared_total_g"] == pytest.approx(503, abs=1)
    assert pd["consumed_g"] == 250

    # Unscaled sum: 200/100*265 + 200/100*86 + 100/100*34 + 3/100*884
    # = 530 + 172 + 34 + 26.52 = 762.52
    unscaled_sum = (200 / 100) * 265 + (200 / 100) * 86 + (100 / 100) * 34 + (3 / 100) * 884
    expected_scaled = unscaled_sum * 250 / pd["prepared_total_g"]

    assert pd["total_kcal"] == pytest.approx(expected_scaled, abs=0.5)
    # Regression guard: pre-fix bug stored the unscaled total
    assert pd["total_kcal"] < 0.7 * unscaled_sum

    # grams_equivalent stays as the PREPARED grams (recipe view)
    paneer_row = next(i for i in pd["ingredients"] if i["name"] == "paneer")
    assert paneer_row["grams_equivalent"] == 200


async def test_enrich_no_portion_unchanged(db, sample_user):
    """Regression: when consumed_g and consumed_fraction are both absent, no scaling."""
    _seed_salad_foods(db)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="salad",
        parsed_data=_salad_parsed_data(),
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    # prepared_total_g still gets computed (always available)
    assert pd["prepared_total_g"] == pytest.approx(503, abs=1)
    assert pd["consumed_g"] is None

    unscaled_sum = (200 / 100) * 265 + (200 / 100) * 86 + (100 / 100) * 34 + (3 / 100) * 884
    assert pd["total_kcal"] == pytest.approx(unscaled_sum, abs=0.5)


async def test_enrich_consumed_fraction_resolves_to_consumed_g(db, sample_user):
    """SPEC-3 named-fraction form: consumed_fraction=0.5 → consumed_g = prepared/2."""
    _seed_salad_foods(db)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="had half of the salad I made",
        parsed_data=_salad_parsed_data(consumed_fraction=0.5),
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    # 503g prepared * 0.5 = 251.5g consumed
    assert pd["prepared_total_g"] == pytest.approx(503, abs=1)
    assert pd["consumed_g"] == pytest.approx(251.5, abs=0.6)

    # total_kcal should be ~half the unscaled sum
    unscaled_sum = (200 / 100) * 265 + (200 / 100) * 86 + (100 / 100) * 34 + (3 / 100) * 884
    assert pd["total_kcal"] == pytest.approx(unscaled_sum / 2, abs=1)


async def test_enrich_fails_loud_when_prepared_total_zero(db, sample_user):
    """SPEC §constraint fail-loud: prepared_total_g=0 + consumed_g set → all totals None."""
    # Ingredient with non-standard unit AND no grams_per_unit AND no matching food
    # → grams resolves to 0, food unresolved → prepared_total_g = 0
    item = ExtractedItem(
        type="meal",
        body_text="had 200g of the mystery dish",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "mystery",
            "ingredients": [
                {
                    "raw_text": "1 dollop unknown_xyz",
                    "name": "unknown_xyz_food",
                    "qty": 1,
                    "unit": "dollop",
                }
            ],
            "is_cheat_meal": False,
            "consumed_g": 200,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] is None
    assert pd["total_protein_g"] is None
    assert pd["total_carbs_g"] is None
    assert pd["total_fat_g"] is None
    assert pd["total_fiber_g"] is None
    assert any(
        "Cannot scale" in s or "prepared_total_g resolved to 0" in s
        for s in pd["resolution_issues"]
    )


async def test_enrich_grams_equivalent_unchanged_under_scaling(db, sample_user):
    """grams_equivalent stays at the PREPARED value even when scaling halves kcal."""
    food = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3.5,
        fat_g_per_100g=21,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="had 100g of the 200g paneer batch",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "paneer",
            "ingredients": [{"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"}],
            "is_cheat_meal": False,
            "consumed_g": 100,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # Recipe view: 200g paneer prepared
    assert ing["grams_equivalent"] == 200
    # Consumed view: half of 592 kcal ≈ 296
    assert ing["kcal"] == pytest.approx(296, abs=1)
    assert pd["total_kcal"] == pytest.approx(296, abs=1)


async def test_enrich_piece_with_llm_grams_per_unit_uses_it(db, sample_user):
    """When the LLM supplies grams_per_unit alongside `piece` for an ambiguous
    food, enrichment uses it (and macros compute correctly). Egg-piece
    well-known case is handled by the hardcoded dict — this test covers
    foods where the LLM did the right thing and gave grams_per_unit."""
    item = ExtractedItem(
        type="meal",
        body_text="1 piece millet uttapam",
        parsed_data={
            "meal_type": "breakfast",
            "meal_name": "millet uttapam",
            "ingredients": [
                {
                    "raw_text": "1 piece millet uttapam",
                    "name": "millet uttapam_xyz",  # force LLM-fallback path
                    "qty": 1,
                    "unit": "piece",
                    "grams_per_unit": 130,  # LLM did the right thing
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]
    # 1 piece × 130g = 130g — uses LLM's grams_per_unit, not the food's serving_weight_g
    assert ing["grams_equivalent"] == pytest.approx(130, abs=1)


async def test_enrich_piece_llm_food_no_grams_per_unit_marks_low_quality(db, sample_user):
    """The cardinal bug: user says '1 piece millet uttapam'. LLM doesn't supply
    grams_per_unit (because prompt currently says `piece` is standard). Food
    lookup creates an LLM-fabricated FoodItem. Without curated evidence for the
    per-piece weight, enrichment must NOT silently use the LLM's serving_weight_g
    guess as ground truth — it must mark the ingredient unresolved so the meal
    routes to the bell as a low-quality extraction.
    """
    # Pre-stage an LLM-source FoodItem (simulates _llm_lookup having run)
    llm_food = FoodItem(
        name="millet uttapam",
        name_normalized="millet uttapam",
        aliases=[],
        serving_weight_g=100,  # LLM's guess — not curated
        kcal_per_100g=180,
        protein_g_per_100g=5,
        carbs_g_per_100g=30,
        fat_g_per_100g=4,
        source="llm",
        confidence="medium",
    )
    db.add(llm_food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="had 1 millet uttapam",
        parsed_data={
            "meal_type": "breakfast",
            "meal_name": "millet uttapam",
            "ingredients": [
                {
                    "raw_text": "1 millet uttapam",
                    "name": "millet uttapam",
                    "qty": 1,
                    "unit": "piece",
                    # No grams_per_unit — LLM thought piece was sufficient
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # Must route to suggestion bell — fail loud, not silently 180 kcal
    assert ing["source"] == "unresolved", (
        f"piece+llm-food without grams_per_unit must be unresolved, got {ing['source']}"
    )
    assert ing["kcal"] == 0
    # is_low_quality_meal_extraction must trap this
    assert is_low_quality_meal_extraction(pd) is True
    # Issue trail records the cause
    assert any("grams_per_unit" in s or "piece" in s for s in pd["resolution_issues"])


async def test_enrich_piece_seed_food_still_resolves(db, sample_user):
    """Curated seed/USDA foods with serving_weight_g remain trustworthy for
    `piece` resolution — only LLM-fabricated rows are gated. Egg-piece via
    hardcoded dict is one well-known case; this covers the seed-row path."""
    seed = FoodItem(
        name="idli",
        name_normalized="idli",
        aliases=[],
        serving_weight_g=50,
        kcal_per_100g=98,
        protein_g_per_100g=2.5,
        carbs_g_per_100g=20,
        fat_g_per_100g=0.5,
        source="seed",
        confidence="high",
    )
    db.add(seed)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="2 idli",
        parsed_data={
            "meal_type": "breakfast",
            "meal_name": "idli",
            "ingredients": [{"raw_text": "2 idli", "name": "idli", "qty": 2, "unit": "piece"}],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]
    assert ing["source"] == "seed"
    assert ing["grams_equivalent"] == pytest.approx(100, abs=1)  # 2 * 50
    assert ing["kcal"] > 0


async def test_enrich_piece_egg_well_known_resolves(db, sample_user):
    """Well-known piece foods (egg) use the hardcoded UNIT_TO_GRAMS dict and
    don't need any FoodItem-level serving_weight_g — they always resolve."""
    egg = FoodItem(
        name="egg",
        name_normalized="egg",
        aliases=[],
        kcal_per_100g=155,
        protein_g_per_100g=13,
        carbs_g_per_100g=1.1,
        fat_g_per_100g=11,
        source="seed",
        confidence="high",
    )
    db.add(egg)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="2 eggs",
        parsed_data={
            "meal_type": "breakfast",
            "meal_name": "eggs",
            "ingredients": [
                {
                    "raw_text": "2 eggs",
                    "name": "egg",
                    "qty": 2,
                    "unit": "piece",
                    "food_hint": "egg",
                }
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]
    # 2 piece × egg(50g) hardcoded = 100g
    assert ing["grams_equivalent"] == pytest.approx(100, abs=1)
    assert ing["kcal"] > 0
    assert is_low_quality_meal_extraction(pd) is False


async def test_enrich_chapati_alias_resolves_to_seed_serving_weight(db, sample_user):
    """End-to-end regression for prod 2026-05-20 bug: '2 chapati' inflated to
    200g/550 kcal because the alias-based local lookup missed the multi-alias
    seed row, fell through to LLM, which returned a row with default
    serving_weight_g=100.

    With the seed `roti, wheat` (alias=["chapati","phulka"], serving_weight_g=40)
    present and NO LLM available, lookup must hit the seed and 2 piece must
    resolve to 80g (not 200g) → ~238 kcal at 297 kcal/100g.
    """
    seed = FoodItem(
        name="roti, wheat",
        name_normalized="roti wheat",
        aliases=["chapati", "phulka"],
        serving_weight_g=40,
        kcal_per_100g=297,
        protein_g_per_100g=11,
        carbs_g_per_100g=56,
        fat_g_per_100g=4,
        fiber_g_per_100g=8,
        source="seed",
        confidence="high",
    )
    db.add(seed)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="2 chapati",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "lunch",
            "ingredients": [
                {"raw_text": "2 chapati", "name": "chapati", "qty": 2, "unit": "piece"}
            ],
            "is_cheat_meal": False,
        },
        confidence=0.9,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["source"] == "seed", f"expected seed hit, got {ing['source']}"
    # 2 piece × seed.serving_weight_g(40) = 80g, NOT 200g via piece+roti hardcoded
    # path either — both end at 80g. The bug was 200g via fallback to LLM row's
    # default serving_weight_g=100.
    assert ing["grams_equivalent"] == pytest.approx(80, abs=1)
    # 80g × 297 kcal/100g = 237.6 kcal
    assert ing["kcal"] == pytest.approx(238, abs=2)
    assert pd["total_kcal"] == pytest.approx(238, abs=2)


async def test_enrich_consumed_g_does_not_scale_over_unresolved_grams(db, sample_user):
    """Prod 2026-09-11 regression: 'Had 800g millet curd rice made with soaked
    millets and water and curd'.

    The millet ingredient resolved to 0g (unit='serving' and the LLM-fabricated
    millet FoodItem has no serving_weight_g), so prepared_total_g summed to only
    200g (water 100 + curd 100). Scaling each ingredient by consumed_g /
    prepared_total_g = 800 / 200 = 4x then inflated the single resolved
    ingredient (curd) to 240 kcal — a wrong-but-plausible total for 800g of
    millet curd rice.

    The scaling step must detect that an ingredient's grams are unresolved and
    refuse to scale (fail loud) instead of redistributing the missing mass onto
    the other ingredients.
    """
    db.add_all(
        [
            FoodItem(
                name="millet",
                name_normalized="millet",
                aliases=[],
                kcal_per_100g=119,
                protein_g_per_100g=3.5,
                carbs_g_per_100g=23.7,
                fat_g_per_100g=1.0,
                fiber_g_per_100g=3.7,
                serving_weight_g=None,  # no natural piece/serving weight
                source="llm",
                confidence="medium",
            ),
            FoodItem(
                name="water",
                name_normalized="water",
                aliases=[],
                kcal_per_100g=0,
                serving_weight_g=100,
                source="llm",
                confidence="medium",
            ),
            FoodItem(
                name="curd",
                name_normalized="curd",
                aliases=["dahi"],
                kcal_per_100g=60,
                protein_g_per_100g=3.5,
                carbs_g_per_100g=4.7,
                fat_g_per_100g=3.3,
                fiber_g_per_100g=0,
                serving_weight_g=100,
                source="seed",
                confidence="high",
            ),
        ]
    )
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="Had 800g millet curd rice made with soaked millets and water and curd",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "millet curd rice",
            "ingredients": [
                {"raw_text": "soaked millets", "name": "millet", "qty": 1, "unit": "serving"},
                {"raw_text": "water", "name": "water", "qty": 1, "unit": "serving"},
                {"raw_text": "curd", "name": "curd", "qty": 1, "unit": "serving"},
            ],
            "is_cheat_meal": False,
            "consumed_g": 800,
        },
        confidence=0.95,
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    millet = next(i for i in pd["ingredients"] if i["name"] == "millet")
    curd = next(i for i in pd["ingredients"] if i["name"] == "curd")

    # Millet grams are genuinely unresolved...
    assert millet["grams_equivalent"] == 0
    # ...so the prepared total is understated and scaling must be refused.
    assert curd["kcal"] == pytest.approx(60, abs=1), "curd must NOT be 4x-inflated to 240"
    assert pd["total_kcal"] is None
    assert any("understat" in s or "resolvable grams" in s for s in pd["resolution_issues"]), pd[
        "resolution_issues"
    ]
    # And the meal must route to the bell instead of auto-committing.
    assert is_low_quality_meal_extraction(pd) is True
