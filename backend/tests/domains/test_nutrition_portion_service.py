"""Phase 4 portion-math service-layer tests.

Covers SPEC-5 (persisted ingredients reflect consumed values) + SPEC-7 (PATCH
accepts portion fields and recomputes server-side) at the service boundary —
no HTTP, no LLM. Includes the cardinal SPEC §acceptance integration test
(salad-of-paneer → ~363 kcal ± 10%) which crosses both enrichment (Plan 04-02)
and persistence (this plan).
"""

from datetime import date

from sqlalchemy import select

from app.ai.enrich import enrich_meal_extractions
from app.ai.schemas import ExtractedItem
from app.domains.foods.models import FoodItem, MealIngredient
from app.domains.nutrition.service import (
    confirm_meal_with_ingredients,
    update_meal_ingredients,
)


def _seed_salad_foods(db):
    """Seed FoodItem rows for the cardinal salad-of-paneer test (no flush)."""
    foods = [
        FoodItem(
            name="paneer",
            name_normalized="paneer",
            aliases=[],
            kcal_per_100g=265,
            protein_g_per_100g=18,
            carbs_g_per_100g=2,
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


# Pre-scaled ingredient rows mirroring what Plan 04-02 produces for a
# 250g-of-503g portion of the salad. These are the values
# confirm_meal_with_ingredients receives in parsed_data["ingredients"].
def _scaled_salad_ingredients():
    # ratio = 250 / 506 ≈ 0.4941 (use 506 here so the test isolates Task 1
    # from Plan 04-02's exact prepared sum)
    ratio = 250 / 506
    return [
        {
            "raw_text": "200g paneer",
            "name": "paneer",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": round(530 * ratio, 1),
            "protein_g": round(36 * ratio, 1),
            "carbs_g": round(4 * ratio, 1),
            "fat_g": round(42 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "200g sweet corn",
            "name": "sweet corn",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": round(172 * ratio, 1),
            "protein_g": round(6.4 * ratio, 1),
            "carbs_g": round(38 * ratio, 1),
            "fat_g": round(2.4 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "100g broccoli",
            "name": "broccoli",
            "qty": 100,
            "unit": "g",
            "grams_equivalent": 100,
            "kcal": round(34 * ratio, 1),
            "protein_g": round(2.8 * ratio, 1),
            "carbs_g": round(7 * ratio, 1),
            "fat_g": round(0.4 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "6 sprays oil",
            "name": "oil",
            "qty": 6,
            "unit": "spray",
            "grams_equivalent": 3,
            "kcal": round(26.5 * ratio, 1),
            "protein_g": 0,
            "carbs_g": 0,
            "fat_g": round(3 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
    ]


def _recipe_view_salad_ingredients():
    """Unscaled ingredient dicts (what the frontend editor holds + sends in PATCH)."""
    return [
        {
            "raw_text": "200g paneer",
            "name": "paneer",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": 530,
            "protein_g": 36,
            "carbs_g": 4,
            "fat_g": 42,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "200g sweet corn",
            "name": "sweet corn",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": 172,
            "protein_g": 6.4,
            "carbs_g": 38,
            "fat_g": 2.4,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "100g broccoli",
            "name": "broccoli",
            "qty": 100,
            "unit": "g",
            "grams_equivalent": 100,
            "kcal": 34,
            "protein_g": 2.8,
            "carbs_g": 7,
            "fat_g": 0.4,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "6 sprays oil",
            "name": "oil",
            "qty": 6,
            "unit": "spray",
            "grams_equivalent": 3,
            "kcal": 26.5,
            "protein_g": 0,
            "carbs_g": 0,
            "fat_g": 3,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
    ]


async def test_confirm_meal_persists_portion_fields(db, sample_user):
    """SPEC-5: confirm_meal_with_ingredients writes prepared_total_g/consumed_g and persists scaled rows verbatim."""
    ingredients = _scaled_salad_ingredients()
    parsed = {
        "meal_type": "dinner",
        "meal_name": "paneer salad",
        "description": "salad",
        "prepared_total_g": 506.0,
        "consumed_g": 250.0,
        "ingredients": ingredients,
    }
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, parsed, source_id=None, log_date=date.today()
    )

    assert log.prepared_total_g == 506.0
    assert log.consumed_g == 250.0

    expected_total = sum(ing["kcal"] for ing in ingredients)
    assert abs(log.total_kcal - expected_total) < 0.5

    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 4

    rows_by_name = {r.name: r for r in rows}
    for src in ingredients:
        row = rows_by_name[src["name"]]
        # confirm does NOT re-scale — kcal/macros are written verbatim.
        assert row.kcal == src["kcal"]
        # grams_equivalent is the PREPARED grams (recipe view), unscaled.
        assert row.grams_equivalent == src["grams_equivalent"]


async def test_confirm_meal_legacy_no_portion_fields_unchanged(db, sample_user):
    """Regression: parsed without portion keys persists prepared/consumed as None and totals unscaled."""
    parsed = {
        "meal_type": "lunch",
        "meal_name": "paneer bhurji",
        "ingredients": [
            {
                "raw_text": "200g paneer",
                "name": "paneer",
                "qty": 200,
                "unit": "g",
                "grams_equivalent": 200,
                "kcal": 530,
                "protein_g": 36,
                "carbs_g": 4,
                "fat_g": 42,
                "fiber_g": None,
                "confidence": "high",
                "source": "seed",
            },
            {
                "raw_text": "1 onion",
                "name": "onion",
                "qty": 1,
                "unit": "piece",
                "grams_equivalent": 110,
                "kcal": 44,
                "protein_g": 1,
                "carbs_g": 10,
                "fat_g": 0,
                "fiber_g": 1,
                "confidence": "high",
                "source": "seed",
            },
        ],
    }
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, parsed, source_id=None, log_date=date.today()
    )
    assert log.prepared_total_g is None
    assert log.consumed_g is None
    assert log.total_kcal == 574  # 530 + 44 — unscaled, full strength


async def test_confirm_meal_fail_loud_when_prepared_total_zero(db, sample_user):
    """When consumed_g is set but prepared_total_g <= 0/None, totals null even if a kcal>0 ingredient is present."""
    parsed = {
        "meal_type": "dinner",
        "meal_name": "mystery soup",
        "consumed_g": 200.0,
        # prepared_total_g intentionally None — simulates Plan 04-02 fail-loud
        "prepared_total_g": None,
        "total_kcal": None,  # mirrors what enrichment writes in this case
        "ingredients": [
            # Critically include an ingredient with kcal>0 and grams_equivalent=0
            # — so without Task 1's override, _recompute_totals would produce a
            # non-None positive total. This isolates the override behavior.
            {
                "raw_text": "1 portion mystery",
                "name": "mystery",
                "qty": 1,
                "unit": "portion",
                "grams_equivalent": 0,
                "kcal": 300,
                "protein_g": 10,
                "carbs_g": 20,
                "fat_g": 5,
                "fiber_g": 0,
                "confidence": "low",
                "source": "user",
            },
        ],
    }
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, parsed, source_id=None, log_date=date.today()
    )
    assert log.consumed_g == 200.0
    assert log.prepared_total_g is None
    # Override fired despite ingredient with kcal=300
    assert log.total_kcal is None
    assert log.total_protein_g is None
    assert log.total_carbs_g is None
    assert log.total_fat_g is None
    assert log.total_fiber_g is None


async def test_update_meal_ingredients_rescales_to_new_consumed_g(db, sample_user):
    """Case B: passing recipe-view ingredients + portion fields scales server-side to consumed values."""
    # Setup: confirm at consumed=250 with already-scaled rows.
    parsed = {
        "meal_type": "dinner",
        "meal_name": "salad",
        "prepared_total_g": 506.0,
        "consumed_g": 250.0,
        "ingredients": _scaled_salad_ingredients(),
    }
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, parsed, source_id=None, log_date=date.today()
    )
    original_total = log.total_kcal
    assert original_total is not None

    # PATCH-equivalent: caller sends recipe-view ingredients + new portion (consumed_g == prepared_total_g).
    recipe_view = _recipe_view_salad_ingredients()
    await update_meal_ingredients(
        db,
        log,
        recipe_view,
        prepared_total_g=506.0,
        consumed_g=506.0,
    )

    assert log.consumed_g == 506.0
    assert log.prepared_total_g == 506.0

    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 4
    rows_by_name = {r.name: r for r in rows}
    expected_total = 0.0
    for src in recipe_view:
        row = rows_by_name[src["name"]]
        # ratio = 1.0 (consumed == prepared), so persisted kcal == recipe-view kcal.
        assert abs(row.kcal - src["kcal"]) < 0.5
        # grams_equivalent unchanged (recipe view).
        assert row.grams_equivalent == src["grams_equivalent"]
        expected_total += src["kcal"]
    assert abs(log.total_kcal - expected_total) < 0.5


async def test_update_meal_ingredients_rescale_existing_rows_only(db, sample_user):
    """Case C: rescale-only path un-scales existing rows by OLD ratio then re-scales by NEW ratio."""
    # Setup: confirmed at consumed=250.
    parsed = {
        "meal_type": "dinner",
        "meal_name": "salad",
        "prepared_total_g": 506.0,
        "consumed_g": 250.0,
        "ingredients": _scaled_salad_ingredients(),
    }
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, parsed, source_id=None, log_date=date.today()
    )
    rows_before = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    kcal_before = {r.name: r.kcal for r in rows_before}
    grams_before = {r.name: r.grams_equivalent for r in rows_before}
    total_before = log.total_kcal

    # Rescale-only PATCH: halve the consumed (250 → 125). new_ingredients=None.
    await update_meal_ingredients(
        db,
        log,
        new_ingredients=None,
        prepared_total_g=506.0,
        consumed_g=125.0,
    )

    assert log.consumed_g == 125.0
    assert log.prepared_total_g == 506.0

    rows_after = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows_after) == 4
    for r in rows_after:
        # New ratio is half the old → each ingredient kcal is half its prior value.
        assert abs(r.kcal - kcal_before[r.name] / 2) < 0.5
        # grams_equivalent unchanged (recipe view).
        assert r.grams_equivalent == grams_before[r.name]
    assert abs(log.total_kcal - total_before / 2) < 0.5


async def test_cardinal_end_to_end_salad_of_paneer(db, sample_user):
    """The cardinal SPEC §acceptance integration test (no LLM in the loop).

    Crosses Plan 04-02 (enrich_meal_extractions) and this plan (confirm_meal_with_ingredients):
    salad with 200g paneer + 200g sweet corn + 100g broccoli + 6 sprays oil; user
    consumed 250g of this salad. Expected log.total_kcal: ~363 kcal (±10%).
    """
    _seed_salad_foods(db)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="made salad with 200g paneer, 200g sweet corn, 100g broccoli and 6 sprays oil. Had 250g of this salad",
        parsed_data={
            "meal_type": "dinner",
            "meal_name": "salad",
            "description": "salad",
            "consumed_g": 250.0,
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
        },
        confidence=0.9,
    )

    items = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    log = await confirm_meal_with_ingredients(
        db, sample_user.id, items[0].parsed_data, source_id=None, log_date=date.today()
    )

    # prepared_total_g = 200 + 200 + 100 + (6 * 0.5) = 503g
    assert abs(log.prepared_total_g - 503) <= 5
    assert log.consumed_g == 250.0

    # The cardinal SPEC §acceptance: ~363 kcal ± 10% (327..399).
    assert log.total_kcal is not None
    assert 327 <= log.total_kcal <= 399, f"log.total_kcal={log.total_kcal} outside ±10% of 363"
    # Regression guard: previous bug stored ~726 kcal (the unscaled total).
    assert log.total_kcal < 500, f"log.total_kcal={log.total_kcal} suggests scaling was skipped"

    # Storage-layer wire-contract invariants (W-8 reinforcement).
    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 4
    # Phase 1 invariant preserved with scaled rows.
    sum_ingredient_kcal = sum(r.kcal for r in rows)
    assert abs(sum_ingredient_kcal - log.total_kcal) < 0.5

    # grams_equivalent stays as the prepared/recipe grams unchanged.
    grams_by_name = {r.name: r.grams_equivalent for r in rows}
    assert grams_by_name["paneer"] == 200
    assert grams_by_name["sweet corn"] == 200
    assert grams_by_name["broccoli"] == 100
    assert grams_by_name["oil"] == 3
