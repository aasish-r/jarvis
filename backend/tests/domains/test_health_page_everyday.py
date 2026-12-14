"""Everyday Health cards: Weight, Food, Sleep, Steps & workouts (#555 T2, AC4/AC5/AC17)."""

from datetime import date, time, timedelta

from app.core.time import today as user_today
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _page(client, headers, **params) -> dict:
    response = await client.get("/api/health/page", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _by_key(page: dict) -> dict[str, dict]:
    return {c["key"]: c for c in page["cards"]}


def _meal(uid: str, day: date, kcal: float, protein: float, meal_type: str = "lunch"):
    return NutritionLog(
        user_id=uid,
        date=day,
        meal_type=meal_type,
        description="meal",
        total_kcal=kcal,
        total_protein_g=protein,
        total_fiber_g=8,
        status="confirmed",
    )


async def test_no_data_means_no_everyday_card(client):
    headers, _ = await _register(client, "ev-empty@example.com")
    page = await _page(client, headers)
    assert page["cards"] == []
    assert page["day_one"] is True


async def test_pending_logs_do_not_count(client, db):
    headers, uid = await _register(client, "ev-pending@example.com")
    today = await user_today(db, uid)
    db.add(WeightLog(user_id=uid, date=today, weight_kg=80, status="pending_review"))
    await db.flush()
    assert (await _page(client, headers))["cards"] == []


async def test_weight_card(client, db):
    headers, uid = await _register(client, "ev-weight@example.com")
    today = await user_today(db, uid)
    for back, kg in ((20, 74.0), (10, 73.0), (1, 72.4)):
        db.add(
            WeightLog(
                user_id=uid, date=today - timedelta(days=back), weight_kg=kg, status="confirmed"
            )
        )
    await db.flush()
    page = await _page(client, headers)
    card = _by_key(page)["weight"]
    assert card["kind"] == "weight"
    assert card["value"] == "72.4 kg"
    assert card["chart"]["form"] == "line"
    assert card["chart"]["range_label"] == "30 days"
    assert len(card["chart"]["points"]) == 3
    assert "Down 1.6 kg" in card["sentence"]
    assert card["empty_line"] is None
    assert "today" not in page

    db.add(WeightLog(user_id=uid, date=today, weight_kg=72.0, status="confirmed"))
    await db.flush()
    page = await _page(client, headers)
    # The headline is the latest weigh-in, whichever day it was.
    assert _by_key(page)["weight"]["value"] == "72.0 kg"


async def test_food_card(client, db):
    headers, uid = await _register(client, "ev-food@example.com")
    today = await user_today(db, uid)
    for back in range(1, 5):
        db.add(_meal(uid, today - timedelta(days=back), 1500, 40))
    await db.flush()
    page = await _page(client, headers)
    card = _by_key(page)["food"]
    assert card["chart"]["form"] == "bars"
    assert card["chart"]["range_label"] == "14 days"
    assert len(card["chart"]["points"]) == 14
    assert card["sentence"]
    assert any("Protein" in f["text"] and f["link"] is None for f in card["footer"])
    assert card["empty_line"] is None
    # The headline is the average over the logged days, not today's figure.
    assert card["value"] == "avg 1,500 kcal"

    db.add(_meal(uid, today, 1640, 90))
    await db.flush()
    page = await _page(client, headers)
    card = _by_key(page)["food"]
    # 4 days of 1,500 and today's 1,640: the average moves with the logged days.
    assert card["value"] == "avg 1,528 kcal"


async def test_food_card_without_target_still_has_a_sentence(client, db):
    headers, uid = await _register(client, "ev-food2@example.com")
    today = await user_today(db, uid)
    db.add(_meal(uid, today - timedelta(days=2), 2000, 100))
    await db.flush()
    card = _by_key(await _page(client, headers))["food"]
    assert (
        "2,000 kcal" in card["sentence"]
        or "Under target" in card["sentence"]
        or ("calories" in card["sentence"])
    )


async def test_sleep_card_from_logs(client, db):
    headers, uid = await _register(client, "ev-sleep@example.com")
    today = await user_today(db, uid)
    for back in range(0, 4):
        db.add(
            SleepLog(
                user_id=uid,
                date=today - timedelta(days=back),
                bed_time=time(23, 0),
                wake_time=time(6, 30),
                status="confirmed",
            )
        )
    await db.flush()
    page = await _page(client, headers)
    card = _by_key(page)["sleep"]
    assert card["kind"] == "sleep"
    assert card["chart"]["range_label"] == "14 nights"
    assert card["chart"]["target"] == 7.5
    assert card["value"] == "avg 7h 30m"
    assert card["sentence"]
    assert card["chart"]["points"]


async def test_activity_card_from_steps_and_workouts(client, db):
    headers, uid = await _register(client, "ev-act@example.com")
    today = await user_today(db, uid)
    monday = today - timedelta(days=today.weekday())
    db.add(
        PhysicalFitnessLog(
            user_id=uid,
            date=monday,
            log_type="workout",
            exercise_name="Run",
            duration_minutes=30,
            status="confirmed",
        )
    )
    db.add(HealthConnectDailyActivity(user_id=uid, date=today - timedelta(days=9), steps=8000))
    await db.flush()
    page = await _page(client, headers)
    card = _by_key(page)["activity"]
    assert card["title"] == "Steps & workouts"
    assert card["chart"]["form"] == "heatmap"
    assert card["chart"]["range_label"] == "12 weeks"
    # Active days over the days the 12-week heatmap covers (it starts on a Monday, so
    # 78 + weekday days): the Monday workout and the 8,000-step day.
    covered = 78 + today.weekday()
    assert card["value"] == f"2 of {covered} days"
    assert {"text": "1 workout this week", "link": None} in card["footer"]
    assert card["empty_line"] is None
    cells = card["chart"]["points"]
    assert all(p["row"] is not None and p["col"] is not None for p in cells)
    assert any(p["y"] == 80.0 for p in cells)  # 8000 steps shown as walking minutes

    db.add(HealthConnectDailyActivity(user_id=uid, date=today, steps=5200))
    await db.flush()
    page = await _page(client, headers)
    # Steps today add a day, unless today is the Monday that already had the workout.
    expected = 2 if monday == today else 3
    assert _by_key(page)["activity"]["value"] == f"{expected} of {covered} days"


async def test_shared_viewer_sees_no_everyday_cards(client, db):
    owner_headers, owner_id = await _register(client, "ev-owner@example.com")
    viewer_headers, viewer_id = await _register(client, "ev-viewer@example.com")
    today = await user_today(db, owner_id)
    db.add(WeightLog(user_id=owner_id, date=today, weight_kg=70, status="confirmed"))
    await db.flush()
    from app.domains.health.access import grant_active_health_access

    await grant_active_health_access(db, owner_id, viewer_id, "viewer")
    await db.flush()
    page = await _page(client, viewer_headers, profile_user_id=owner_id)
    assert page["is_owner"] is False
    assert page["cards"] == []


async def test_one_logged_day_reads_in_the_singular(client, db):
    headers, uid = await _register(client, "ev-food-one@example.com")
    today = await user_today(db, uid)
    db.add(_meal(uid, today, 178, 6))
    await db.flush()
    sentence = _by_key(await _page(client, headers))["food"]["sentence"]
    assert "1 logged day" in sentence
    assert "1 logged days" not in sentence
