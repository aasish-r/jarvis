import uuid
from datetime import date, datetime  # noqa: F401

from app.core.models import User
from app.domains.fitness.weight_models import WeightLog
from app.domains.foods.models import FoodItem, MealIngredient
from app.domains.profiles.models import UserProfile


async def test_create_weight_log(db):
    user = User(email="w@e.com", password_hash="x", name="W")
    db.add(user)
    await db.flush()
    log = WeightLog(user_id=user.id, date=date.today(), weight_kg=72.4)
    db.add(log)
    await db.flush()
    assert log.id is not None and log.weight_kg == 72.4


async def test_create_user_profile(db):
    user = User(email="p@e.com", password_hash="x", name="P")
    db.add(user)
    await db.flush()
    profile = UserProfile(
        user_id=user.id,
        sex_at_birth="male",
        birth_year=1992,
        height_cm=178.0,
        activity_level="moderate",
    )
    db.add(profile)
    await db.flush()
    assert profile.user_id == user.id
    assert profile.weekly_cheat_meals_limit == 2  # default


async def test_create_food_item(db):
    food = FoodItem(
        id=str(uuid.uuid4()),
        name="paneer",
        name_normalized="paneer",
        aliases=["cottage cheese"],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3.5,
        fat_g_per_100g=21,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()
    assert food.id


async def test_create_meal_ingredient(db):
    from app.domains.nutrition.models import NutritionLog

    user = User(email="m@e.com", password_hash="x", name="M")
    db.add(user)
    await db.flush()
    log = NutritionLog(
        user_id=user.id,
        date=date.today(),
        meal_type="lunch",
        description="paneer bhurji",
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    ing = MealIngredient(
        nutrition_log_id=log.id,
        food_item_id=None,
        raw_text="200g paneer",
        name="paneer",
        qty=200,
        unit="g",
        grams_equivalent=200,
        kcal=592,
        protein_g=50,
        carbs_g=7,
        fat_g=42,
        confidence="high",
        source="seed",
    )
    db.add(ing)
    await db.flush()
    assert ing.id is not None
