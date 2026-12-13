import pytest
from sqlalchemy import func, select

from app.domains.nutrition.models import NutritionLog


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_nutrition_log_declares_fitness_effect(client, auth_headers):
    # Nutrition writes declare the `fitness` Effect (the fitness surface renders
    # the day's meals), so the client's fitness reconciliation runs on create.
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "egg"},
    )
    assert res.status_code == 200, res.text
    assert res.headers.get("x-data-effects") == "fitness"


async def test_nutrition_log_is_skipped_default(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "egg"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_skipped"] is False


async def test_create_meal_log(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "breakfast",
            "description": "Oatmeal",
            "total_kcal": 300,
        },
    )
    assert res.status_code == 200
    assert res.json()["description"] == "Oatmeal"
    assert res.json()["total_kcal"] == 300


async def test_nutrition_log_has_totals(db):
    from datetime import date, time

    from app.core.models import User
    from app.domains.nutrition.models import NutritionLog

    user = User(email="totals@e.com", password_hash="x", name="T")
    db.add(user)
    await db.flush()
    log = NutritionLog(
        user_id=user.id,
        date=date.today(),
        meal_type="lunch",
        description="paneer bhurji",
        meal_name="paneer bhurji",
        consumed_at_time=time(13, 30),
        total_kcal=480,
        total_protein_g=42,
        total_carbs_g=28,
        total_fat_g=18,
        total_fiber_g=4,
    )
    db.add(log)
    await db.flush()
    assert log.total_kcal == 480
    assert log.meal_name == "paneer bhurji"


async def test_cheat_meal_flag(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "dinner",
            "description": "Pizza",
            "is_cheat_meal": True,
        },
    )
    assert res.json()["is_cheat_meal"] is True


async def _count(db, user_id: str | None = None) -> int:
    query = select(func.count()).select_from(NutritionLog)
    if user_id is not None:
        query = query.where(NutritionLog.user_id == user_id)
    return (await db.execute(query)).scalar_one()


async def test_list_route_is_gone(client, auth_headers, db):
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "lunch",
            "description": "Salad",
        },
    )
    # No client lists every log; the unbounded GET /logs was removed (#578).
    assert (await client.get("/api/nutrition/logs", headers=auth_headers)).status_code == 405
    assert await _count(db) == 1


async def test_update_nutrition_confirm(client, auth_headers):
    c = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "meal_type": "lunch",
            "description": "Salad",
        },
    )
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/nutrition/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_nutrition_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/nutrition/logs",
        headers=h1,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "A"},
    )
    await client.post(
        "/api/nutrition/logs",
        headers=h2,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "B"},
    )
    assert await _count(db, r1.json()["user"]["id"]) == 1
    assert await _count(db, r2.json()["user"]["id"]) == 1


async def test_create_skip_happy_path(db, sample_user):
    from datetime import date as date_type

    from app.domains.nutrition.service import create_skip

    skip = await create_skip(db, sample_user.id, date_type(2026, 5, 1), "breakfast")
    assert skip.is_skipped is True
    assert skip.total_kcal == 0
    assert skip.meal_type == "breakfast"
    assert skip.status == "confirmed"
    assert skip.description == "Skipped"


async def test_create_skip_rejects_non_main_meal(db, sample_user):
    from datetime import date as date_type

    from app.domains.nutrition.service import create_skip

    with pytest.raises(ValueError, match="meal_type must be one of"):
        await create_skip(db, sample_user.id, date_type(2026, 5, 1), "snack")


async def test_create_skip_idempotent(db, sample_user):
    from datetime import date as date_type

    from sqlalchemy import select

    from app.domains.nutrition.models import NutritionLog
    from app.domains.nutrition.service import create_skip

    a = await create_skip(db, sample_user.id, date_type(2026, 5, 1), "lunch")
    b = await create_skip(db, sample_user.id, date_type(2026, 5, 1), "lunch")
    assert a.id == b.id
    rows = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == sample_user.id,
                    NutritionLog.date == date_type(2026, 5, 1),
                    NutritionLog.meal_type == "lunch",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1


async def test_create_skip_rejects_when_meal_already_logged(db, sample_user):
    from datetime import date as date_type

    from app.domains.nutrition.models import NutritionLog
    from app.domains.nutrition.service import create_skip

    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=date_type(2026, 5, 1),
            meal_type="dinner",
            description="pizza",
            total_kcal=900,
            status="confirmed",
        )
    )
    await db.flush()
    with pytest.raises(ValueError, match="already logged"):
        await create_skip(db, sample_user.id, date_type(2026, 5, 1), "dinner")


async def test_post_skip_creates_log(client, auth_headers):
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "breakfast"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["is_skipped"] is True
    assert body["meal_type"] == "breakfast"
    assert body["total_kcal"] == 0
    assert body["status"] == "confirmed"


async def test_post_skip_rejects_snack(client, auth_headers):
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "snack"},
    )
    assert res.status_code == 400
    assert "meal_type" in res.json()["detail"]


async def test_post_skip_idempotent(client, auth_headers):
    a = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "lunch"},
    )
    b = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "lunch"},
    )
    assert a.status_code == 201
    assert b.status_code == 201
    assert a.json()["id"] == b.json()["id"]


async def test_post_skip_conflicts_with_logged_meal(client, auth_headers):
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "dinner", "description": "pizza"},
    )
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "dinner"},
    )
    assert res.status_code == 409
    assert "already logged" in res.json()["detail"]
