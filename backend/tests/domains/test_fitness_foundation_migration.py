from app.core.models import Base


async def test_weight_logs_columns():
    insp_columns = {c.name for c in Base.metadata.tables["weight_logs"].columns}
    assert insp_columns >= {
        "id",
        "user_id",
        "source_id",
        "date",
        "weight_kg",
        "notes",
        "status",
        "created_at",
        "updated_at",
    }


async def test_food_items_columns():
    cols = {c.name for c in Base.metadata.tables["food_items"].columns}
    assert "kcal_per_100g" in cols
    assert "name_normalized" in cols
    assert "created_by" in cols


async def test_meal_ingredients_fk_cascade():
    fks = list(Base.metadata.tables["meal_ingredients"].foreign_keys)
    nutrition_fk = next(f for f in fks if f.column.table.name == "nutrition_logs")
    assert nutrition_fk.ondelete == "CASCADE"


async def test_nutrition_logs_columns_changed():
    cols = {c.name for c in Base.metadata.tables["nutrition_logs"].columns}
    assert "calories" not in cols
    assert {"meal_name", "consumed_at_time", "total_kcal", "total_protein_g"} <= cols
