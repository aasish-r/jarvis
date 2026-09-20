from datetime import date

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.nutrition.models import NutritionLog


async def _register(client, email="days@e.com"):
    res = await client.post(
        "/api/auth/register", json={"email": email, "password": "p", "name": "D"}
    )
    body = res.json()
    return {"id": body["user"]["id"], "token": body["token"]}


def _headers(user):
    return {"Authorization": f"Bearer {user['token']}"}


async def _meal(db, user_id, day, *, skipped=False, status="confirmed"):
    db.add(
        NutritionLog(
            user_id=user_id,
            date=day,
            meal_type="breakfast" if skipped else "lunch",
            description="Skipped" if skipped else "test meal",
            total_kcal=0 if skipped else 500,
            is_skipped=skipped,
            status=status,
        )
    )
    await db.flush()


async def _workout(db, user_id, day, *, status="confirmed"):
    db.add(
        PhysicalFitnessLog(
            user_id=user_id,
            date=day,
            log_type="exercise",
            exercise_name="running",
            duration_minutes=30,
            status=status,
        )
    )
    await db.flush()


async def _weight(db, user_id, day, *, status="confirmed"):
    db.add(
        WeightLog(
            user_id=user_id,
            date=day,
            weight_kg=75.0,
            status=status,
        )
    )
    await db.flush()


async def test_days_requires_auth(client):
    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07")
    assert r.status_code == 401


async def test_days_empty_range(client):
    user = await _register(client)
    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07", headers=_headers(user))
    assert r.status_code == 200
    assert r.json() == {"days": []}


async def test_days_union_of_meal_workout_and_weight(client, db):
    user = await _register(client)
    d1, d2, d3 = date(2026, 5, 1), date(2026, 5, 2), date(2026, 5, 3)
    await _meal(db, user["id"], d1)  # meal-only
    await _workout(db, user["id"], d2)  # workout-only
    await _weight(db, user["id"], d3)  # weight-only

    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07", headers=_headers(user))
    assert r.json()["days"] == ["2026-05-01", "2026-05-02", "2026-05-03"]


async def test_days_dedupes_multiple_rows_on_one_day(client, db):
    user = await _register(client)
    day = date(2026, 5, 2)
    await _meal(db, user["id"], day)
    await _meal(db, user["id"], day)
    await _workout(db, user["id"], day)
    await _weight(db, user["id"], day)

    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07", headers=_headers(user))
    assert r.json()["days"] == ["2026-05-02"]


async def test_days_counts_skipped_meal(client, db):
    user = await _register(client)
    day = date(2026, 5, 5)
    await _meal(db, user["id"], day, skipped=True)

    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07", headers=_headers(user))
    assert r.json()["days"] == ["2026-05-05"]


async def test_days_excludes_out_of_range_unconfirmed_and_other_users(client, db):
    user = await _register(client, "a@e.com")
    other = await _register(client, "b@e.com")

    await _meal(db, user["id"], date(2026, 5, 2))  # in range
    await _meal(db, user["id"], date(2026, 4, 20))  # before range
    await _meal(db, other["id"], date(2026, 5, 3))  # other user, in range
    await _meal(db, user["id"], date(2026, 5, 4), status="pending_review")  # unconfirmed
    await _workout(db, user["id"], date(2026, 5, 6), status="pending_review")  # unconfirmed
    await _weight(db, user["id"], date(2026, 5, 7), status="pending_review")  # unconfirmed

    r = await client.get("/api/fitness/days?from=2026-05-01&to=2026-05-07", headers=_headers(user))
    assert r.json()["days"] == ["2026-05-02"]


async def test_days_rejects_inverted_range(client):
    user = await _register(client)
    r = await client.get("/api/fitness/days?from=2026-05-07&to=2026-05-01", headers=_headers(user))
    assert r.status_code == 422


async def test_days_rejects_overlong_range(client):
    user = await _register(client)
    r = await client.get("/api/fitness/days?from=2020-01-01&to=2026-01-01", headers=_headers(user))
    assert r.status_code == 422
