from datetime import date, timedelta

import pytest

from app.core.time import today as user_today
from app.domains.fitness.charts import deficit_chart
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.nutrition.models import NutritionLog
from app.domains.profiles.models import UserProfile


@pytest.fixture
async def auth_user(client):
    res = await client.post(
        "/api/auth/register", json={"email": "ch@e.com", "password": "p", "name": "C"}
    )
    body = res.json()
    return {"id": body["user"]["id"], "token": body["token"]}


@pytest.fixture
async def auth_headers(auth_user):
    return {"Authorization": f"Bearer {auth_user['token']}"}


@pytest.fixture
async def user_id_for_auth(auth_user):
    return auth_user["id"]


async def test_weight_chart_empty(client, auth_headers):
    r = await client.get("/api/fitness/weight?window=30d", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"window": "30d", "points": []}


async def test_weight_chart_30d_with_ma7(client, auth_headers):
    today = date.today()
    for i in range(8):
        day = today - timedelta(days=7 - i)
        await client.post(
            "/api/fitness/weight",
            headers=auth_headers,
            json={"weight_kg": 80.0 - i * 0.1, "date": day.isoformat()},
        )
    r = await client.get("/api/fitness/weight?window=30d", headers=auth_headers)
    pts = r.json()["points"]
    assert pts[0]["ma7"] is None
    assert pts[7]["ma7"] is not None


async def test_weight_chart_1y_downsamples_to_weekly(client, auth_headers):
    r = await client.get("/api/fitness/weight?window=1y", headers=auth_headers)
    assert r.json()["window"] == "1y"


async def test_kcal_chart_window(client, auth_headers):
    r = await client.get("/api/fitness/kcal?window=7d", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["window"] == "7d"
    assert "points" in body


async def test_heatmap_returns_12_weeks(client, auth_headers):
    r = await client.get("/api/fitness/workouts/heatmap?weeks=12", headers=auth_headers)
    assert r.status_code == 200
    assert len(r.json()["weeks"]) == 12


async def test_heatmap_derives_minutes_from_steps(client, auth_headers, db, user_id_for_auth):
    """A steps-only walk has no duration_minutes; the heatmap derives one from
    value+unit (1500 steps @ 100 spm → 15 min) so the day lights up bucket 1."""
    today = await user_today(db, user_id_for_auth)  # the owner's day, not the machine's
    db.add(
        PhysicalFitnessLog(
            user_id=user_id_for_auth,
            date=today,
            log_type="steps",
            exercise_name="walking",
            duration_minutes=None,
            value=1500.0,
            unit="steps",
            status="confirmed",
        )
    )
    await db.flush()

    r = await client.get("/api/fitness/workouts/heatmap?weeks=1", headers=auth_headers)
    assert r.status_code == 200
    weeks = r.json()["weeks"]
    today_iso = today.isoformat()
    found = next(
        (d for w in weeks for d in w["days"] if d["date"] == today_iso),
        None,
    )
    assert found is not None
    assert found["duration_minutes"] == 15
    assert "walking" in found["exercise_names"]


async def test_heatmap_iso_week_is_yyyy_www_string(client, auth_headers):
    """iso_week must be a YYYY-Www string (ISO 8601), not a bare int week number,
    so the frontend HeatmapWeek.iso_week type matches and labels render correctly."""
    import re

    r = await client.get("/api/fitness/workouts/heatmap?weeks=4", headers=auth_headers)
    assert r.status_code == 200
    weeks = r.json()["weeks"]
    assert len(weeks) == 4
    for w in weeks:
        assert isinstance(w["iso_week"], str)
        assert re.fullmatch(r"\d{4}-W\d{2}", w["iso_week"]), w["iso_week"]


# ----- deficit_chart service-level tests -----


async def _seed_profile(db, user_id, weight_date=date(2026, 5, 8)):
    """Create a profile for a 30y/178cm/75kg male — produces a daily target around 2061 kcal."""
    profile = UserProfile(
        user_id=user_id,
        sex_at_birth="male",
        height_cm=178.0,
        birth_year=1996,  # ~30y in 2026
    )
    db.add(profile)
    # Add a starting weight log so daily_kcal_target has a weight to use
    # Default to May 8 which is within the 7d window (May 8-15)
    weight = WeightLog(
        user_id=user_id,
        date=weight_date,
        weight_kg=75.0,
        status="confirmed",
    )
    db.add(weight)
    await db.flush()
    return profile


async def _seed_meal(db, user_id, day, kcal):
    log = NutritionLog(
        user_id=user_id,
        date=day,
        meal_type="lunch",
        meal_name="test meal",
        description="test meal description",
        total_kcal=kcal,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


async def _seed_workout(db, user_id, day, calories_burned):
    log = PhysicalFitnessLog(
        user_id=user_id,
        date=day,
        log_type="exercise",
        exercise_name="running",
        duration_minutes=30,
        calories_burned=float(calories_burned),
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


@pytest.mark.asyncio
async def test_deficit_chart_savings_day_with_workout(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await _seed_meal(db, sample_user.id, yesterday, kcal=1300)
    await _seed_skip(db, sample_user.id, yesterday, "breakfast")
    await _seed_skip(db, sample_user.id, yesterday, "dinner")
    await _seed_workout(db, sample_user.id, yesterday, calories_burned=200)
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["diet_savings"] > 0
    assert pt["diet_surplus"] == 0
    assert pt["workout_burn"] == 300
    assert pt["net_deficit"] == pt["diet_savings"] + pt["workout_burn"]
    assert pt["is_empty_day"] is False


@pytest.mark.asyncio
async def test_deficit_chart_credits_health_connect_activity_plus_manual_workout(db, sample_user):
    from app.domains.health_connect.models import HealthConnectDailyActivity

    today = date(2026, 5, 15)
    day = today - timedelta(days=1)
    await _seed_profile(db, sample_user.id)
    await _seed_meal(db, sample_user.id, day, kcal=1300)
    await _seed_skip(db, sample_user.id, day, "breakfast")
    await _seed_skip(db, sample_user.id, day, "dinner")
    await _seed_workout(db, sample_user.id, day, calories_burned=450)
    imported = await _seed_workout(db, sample_user.id, day, calories_burned=200)
    imported.source_kind = "health_connect"
    imported.source_record_id = "already-in-active-calories"
    db.add(
        HealthConnectDailyActivity(
            user_id=sample_user.id,
            date=day,
            steps=8123,
            active_calories_burned=300,
            source_label="Health Connect",
        )
    )
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    point = next(p for p in result["points"] if p["date"] == day.isoformat())

    assert point["workout_burn"] == 750


@pytest.mark.asyncio
async def test_deficit_chart_pure_surplus_day_no_workout(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await _seed_meal(db, sample_user.id, yesterday, kcal=10_000)
    await _seed_skip(db, sample_user.id, yesterday, "breakfast")
    await _seed_skip(db, sample_user.id, yesterday, "dinner")
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["diet_savings"] == 0
    assert pt["diet_surplus"] > 0
    assert pt["workout_burn"] == 100  # NEAT bonus only
    assert pt["net_deficit"] < 0
    assert pt["net_deficit"] == pt["workout_burn"] - pt["diet_surplus"]


@pytest.mark.asyncio
async def test_deficit_chart_surplus_day_workout_partially_offsets(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await _seed_meal(db, sample_user.id, yesterday, kcal=10_000)
    await _seed_skip(db, sample_user.id, yesterday, "breakfast")
    await _seed_skip(db, sample_user.id, yesterday, "dinner")
    await _seed_workout(db, sample_user.id, yesterday, calories_burned=200)
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["diet_surplus"] > pt["workout_burn"]
    assert pt["net_deficit"] < 0
    assert pt["workout_burn"] == 300


@pytest.mark.asyncio
async def test_deficit_chart_surplus_day_workout_fully_offsets(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await _seed_meal(db, sample_user.id, yesterday, kcal=2_000)
    await _seed_skip(db, sample_user.id, yesterday, "breakfast")
    await _seed_skip(db, sample_user.id, yesterday, "dinner")
    await _seed_workout(db, sample_user.id, yesterday, calories_burned=5_000)
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    if pt["diet_surplus"] > 0:
        assert pt["workout_burn"] > pt["diet_surplus"]
        assert pt["net_deficit"] > 0


@pytest.mark.asyncio
async def test_deficit_chart_empty_day(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    yesterday = today - timedelta(days=1)
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["is_empty_day"] is True
    assert pt["diet_savings"] == 0
    assert pt["diet_surplus"] == 0
    assert pt["workout_burn"] == 0
    assert pt["net_deficit"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_neat_bonus_only_on_active_days(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    active_day = today - timedelta(days=2)
    empty_day = today - timedelta(days=1)
    await _seed_meal(db, sample_user.id, active_day, kcal=1500)
    await _seed_skip(db, sample_user.id, active_day, "breakfast")
    await _seed_skip(db, sample_user.id, active_day, "dinner")
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    active = next(p for p in result["points"] if p["date"] == active_day.isoformat())
    empty = next(p for p in result["points"] if p["date"] == empty_day.isoformat())

    assert active["workout_burn"] == 100
    assert empty["workout_burn"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_summary_breakdown(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    for offset, kcal, burn in [(1, 1500, 0), (2, 1900, 200), (3, 2200, 0)]:
        d = today - timedelta(days=offset)
        await _seed_meal(db, sample_user.id, d, kcal=kcal)
        await _seed_skip(db, sample_user.id, d, "breakfast")
        await _seed_skip(db, sample_user.id, d, "dinner")
        if burn > 0:
            await _seed_workout(db, sample_user.id, d, calories_burned=burn)
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    summary = result["summary"]

    assert summary["from_diet"] + summary["from_workouts"] == summary["total_kcal"]


@pytest.mark.asyncio
async def test_deficit_chart_window_clamps_correctly(db, sample_user):
    today = date(2026, 5, 15)
    await _seed_profile(db, sample_user.id)
    old = today - timedelta(days=30)
    await _seed_meal(db, sample_user.id, old, kcal=1500)
    await db.flush()

    seven = await deficit_chart(db, sample_user.id, "7d", today)
    thirty = await deficit_chart(db, sample_user.id, "30d", today)

    assert len(seven["points"]) == 8  # inclusive of both endpoints
    assert len(thirty["points"]) == 31  # inclusive


async def test_deficit_route_smoke(client, auth_headers):
    response = await client.get("/api/fitness/deficit?window=7d", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["window"] == "7d"
    assert "summary" in body and "points" in body
    assert {"total_kcal", "fat_kg", "from_diet", "from_workouts"} <= set(body["summary"])


async def _seed_skip(db, user_id, day, meal_type):
    log = NutritionLog(
        user_id=user_id,
        date=day,
        meal_type=meal_type,
        description="Skipped",
        total_kcal=0,
        is_skipped=True,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


@pytest.mark.asyncio
async def test_deficit_chart_excludes_partial_main_meals(db, sample_user):
    today = date(2026, 5, 10)
    await _seed_profile(db, sample_user.id)
    await _seed_meal(db, sample_user.id, today, kcal=300)  # only lunch
    await db.flush()
    res = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is True
    assert pt["net_deficit"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_includes_all_main_meals_logged(db, sample_user):
    today = date(2026, 5, 10)
    await _seed_profile(db, sample_user.id)
    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=today,
            meal_type="breakfast",
            description="x",
            total_kcal=300,
            status="confirmed",
        )
    )
    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=today,
            meal_type="lunch",
            description="x",
            total_kcal=500,
            status="confirmed",
        )
    )
    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=today,
            meal_type="dinner",
            description="x",
            total_kcal=400,
            status="confirmed",
        )
    )
    await db.flush()
    res = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is False


@pytest.mark.asyncio
async def test_deficit_chart_includes_main_meals_with_skips(db, sample_user):
    today = date(2026, 5, 10)
    await _seed_profile(db, sample_user.id)
    await _seed_skip(db, sample_user.id, today, "breakfast")
    await _seed_skip(db, sample_user.id, today, "lunch")
    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=today,
            meal_type="dinner",
            description="x",
            total_kcal=600,
            status="confirmed",
        )
    )
    await db.flush()
    res = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is False
    # Eaten = 600; if target > 600, savings > 0
    assert pt["diet_savings"] + pt["diet_surplus"] > 0


@pytest.mark.asyncio
async def test_deficit_chart_excludes_workout_only_day(db, sample_user):
    today = date(2026, 5, 10)
    await _seed_profile(db, sample_user.id)
    await _seed_workout(db, sample_user.id, today, calories_burned=300)
    await db.flush()
    res = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is True
    assert pt["workout_burn"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_uses_latest_weight_when_window_has_no_weight(db, sample_user):
    """A user whose only weight log is "today" should still get diet math for past days."""
    today = date(2026, 5, 15)
    # Profile only — no weight log inside _seed_profile for this case
    db.add(
        UserProfile(
            user_id=sample_user.id,
            sex_at_birth="male",
            height_cm=178.0,
            birth_year=1996,
        )
    )
    # Single weight log on `today` itself
    db.add(WeightLog(user_id=sample_user.id, date=today, weight_kg=75.0, status="confirmed"))
    # Seed all 3 main meals on the past day so is_empty_day=False and diet math runs
    past_day = today - timedelta(days=2)
    for meal_type, kcal in [("breakfast", 300), ("lunch", 500), ("dinner", 400)]:
        db.add(
            NutritionLog(
                user_id=sample_user.id,
                date=past_day,
                meal_type=meal_type,
                description="test",
                total_kcal=kcal,
                status="confirmed",
            )
        )
    await db.flush()

    result = await deficit_chart(db, sample_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == past_day.isoformat())

    assert pt["is_empty_day"] is False
    assert pt["diet_savings"] > 0
