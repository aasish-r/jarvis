"""A measured goal's current value comes from data (#555 T4, AC21)."""

from datetime import timedelta

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.goals import ListGoalsInput
from app.core.time import today as today_helper
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import upsert_weight
from app.domains.goals.service import get_goal
from app.domains.health_connect.models import HealthConnectDailyActivity


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _goals_list(db, user_id: str, today) -> dict[str, dict]:
    capability = build_default_registry().get("goals.list")
    result = await capability.run(
        CapabilityContext(db=db, user_id=user_id, today=today), ListGoalsInput()
    )
    return {goal["id"]: goal for goal in result.output["goals"]}


async def test_a_weigh_in_moves_the_goal_in_goals_and_health_alike(client, db):
    headers, user_id = await _register(client, "measure-weight@example.com")
    today = await today_helper(db, user_id)
    created = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Get to 70 kg", "target_value": 70, "target_unit": "kg", "measure": "weight"},
    )
    goal_id = created.json()["id"]

    # The same service the fitness.log_weight capability writes through.
    await upsert_weight(db, user_id, 74.1, today - timedelta(days=3))
    await upsert_weight(db, user_id, 72.4, today)
    await db.commit()

    listed = {g["id"]: g for g in (await client.get("/api/goals", headers=headers)).json()}
    assert listed[goal_id]["current_value"] == 72.4
    single = await get_goal(db, user_id, goal_id)
    assert single.current_value == 72.4
    assert (await _goals_list(db, user_id, today))[goal_id]["current_value"] == 72.4

    page = (await client.get("/api/health/page", headers=headers)).json()
    weight = next(card for card in page["cards"] if card["key"] == "weight")
    assert weight["goal"]["id"] == goal_id
    assert weight["goal"]["progress"].startswith("1.7 of ")

    # A newer weigh-in moves every surface; nobody typed progress.
    await upsert_weight(db, user_id, 71.9, today)
    await db.commit()
    listed = {g["id"]: g for g in (await client.get("/api/goals", headers=headers)).json()}
    assert listed[goal_id]["current_value"] == 71.9
    assert (await _goals_list(db, user_id, today))[goal_id]["current_value"] == 71.9


async def test_a_manual_progress_value_does_not_override_the_data(client, db):
    headers, user_id = await _register(client, "measure-manual@example.com")
    today = await today_helper(db, user_id)
    goal_id = (
        await client.post(
            "/api/goals",
            headers=headers,
            json={"name": "Get to 70 kg", "target_value": 70, "measure": "weight"},
        )
    ).json()["id"]
    await upsert_weight(db, user_id, 73.0, today)
    await db.commit()

    patched = await client.patch(
        f"/api/goals/{goal_id}", headers=headers, json={"current_value": 10}
    )
    assert patched.json()["current_value"] == 73.0


async def test_weekly_measures_count_this_week(client, db):
    headers, user_id = await _register(client, "measure-week@example.com")
    today = await today_helper(db, user_id)
    monday = today - timedelta(days=today.weekday())
    for name, measure, target in (
        ("Run 4 times a week", "workouts", 4),
        ("70k steps a week", "steps", 70000),
    ):
        await client.post(
            "/api/goals",
            headers=headers,
            json={"name": name, "target_value": target, "measure": measure},
        )
    db.add_all(
        [
            PhysicalFitnessLog(user_id=user_id, date=today, log_type="run", status="confirmed"),
            PhysicalFitnessLog(user_id=user_id, date=monday, log_type="swim", status="confirmed"),
            # Last week's workout is not this week's.
            PhysicalFitnessLog(
                user_id=user_id,
                date=monday - timedelta(days=1),
                log_type="run",
                status="confirmed",
            ),
            HealthConnectDailyActivity(user_id=user_id, date=today, steps=8000),
            HealthConnectDailyActivity(
                user_id=user_id, date=monday - timedelta(days=2), steps=9000
            ),
        ]
    )
    await db.commit()

    listed = {g["name"]: g for g in (await client.get("/api/goals", headers=headers)).json()}
    # Both this-week logs count even when the owner's Monday is today.
    assert listed["Run 4 times a week"]["current_value"] == 2
    assert listed["70k steps a week"]["current_value"] == 8000


async def test_a_goal_without_a_measure_keeps_its_typed_value(client, db):
    headers, _ = await _register(client, "measure-none@example.com")
    goal_id = (
        await client.post("/api/goals", headers=headers, json={"name": "Read 12 books"})
    ).json()["id"]
    patched = await client.patch(
        f"/api/goals/{goal_id}", headers=headers, json={"current_value": 3}
    )
    assert patched.json()["current_value"] == 3
    listed = {g["id"]: g for g in (await client.get("/api/goals", headers=headers)).json()}
    assert listed[goal_id]["current_value"] == 3


async def test_sleep_goal_reads_the_average_night(client, db):
    from datetime import time

    from app.domains.sleep.models import SleepLog

    headers, user_id = await _register(client, "measure-sleep@example.com")
    today = await today_helper(db, user_id)
    await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Sleep 7.5 h", "target_value": 7.5, "measure": "sleep"},
    )
    for offset, wake in ((1, time(7, 0)), (2, time(6, 0))):
        db.add(
            SleepLog(
                user_id=user_id,
                date=today - timedelta(days=offset),
                bed_time=time(23, 0),
                wake_time=wake,
                status="confirmed",
            )
        )
    await db.commit()

    listed = (await client.get("/api/goals", headers=headers)).json()
    assert listed[0]["current_value"] == 7.5
