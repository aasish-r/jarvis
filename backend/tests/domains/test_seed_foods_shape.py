from collections import Counter

from app.domains.fitness.seed_foods import SEED_FOODS


def test_seed_foods_minimum_count():
    assert len(SEED_FOODS) >= 250, f"need ~300 foods, got {len(SEED_FOODS)}"


def test_seed_foods_required_columns():
    required = {
        "name",
        "kcal_per_100g",
        "protein_g_per_100g",
        "carbs_g_per_100g",
        "fat_g_per_100g",
        "serving_weight_g",
    }
    for food in SEED_FOODS:
        missing = required - set(food.keys())
        assert not missing, f"{food.get('name')} missing {missing}"


def test_seed_foods_unique_names():
    names = [f["name"] for f in SEED_FOODS]
    dupes = [n for n, c in Counter(names).items() if c > 1]
    assert not dupes, f"duplicate names: {dupes}"


def test_seed_foods_macros_nonnegative():
    for f in SEED_FOODS:
        for col in ("kcal_per_100g", "protein_g_per_100g", "carbs_g_per_100g", "fat_g_per_100g"):
            assert f[col] >= 0, f"{f['name']} has negative {col}"
