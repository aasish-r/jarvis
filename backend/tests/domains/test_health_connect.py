from datetime import date, datetime

import bcrypt
from sqlalchemy import select

from app.domains.wellbeing.models import WellbeingDevice


async def test_device_sync_imports_health_connect_records(client, db, sample_user):
    """A valid device upload creates only Health Connect-sourced records."""
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.health.models import MenstrualCycle
    from app.domains.health_connect.models import HealthConnectDailyActivity, HealthConnectSync

    credential = "device-test-value"
    device = WellbeingDevice(
        user_id=sample_user.id,
        name="Pixel",
        token_hash=bcrypt.hashpw(credential.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()

    response = await client.post(
        "/api/health-connect/sync",
        headers={"Authorization": f"Bearer {device.id}.{credential}"},
        json={
            "cursor": "v1",
            "periods": [
                {"source_id": "period-1", "start_date": "2026-08-01", "end_date": "2026-08-05"}
            ],
            "workouts": [
                {
                    "source_id": "workout-1",
                    "date": "2026-08-04",
                    "start_time": "2026-08-04T08:00:00+05:30",
                    "end_time": "2026-08-04T08:30:00+05:30",
                    "workout_type": "running",
                    "calories_burned": 240,
                }
            ],
            "daily_activity": [
                {"date": "2026-08-04", "steps": 8123, "active_calories_burned": 456.7}
            ],
        },
    )

    assert response.status_code == 200, response.text
    effects = response.headers.get("x-data-effects", "").split(",")
    assert "health" in effects
    assert "fitness" in effects
    assert (
        await db.scalar(
            select(HealthConnectSync).where(HealthConnectSync.user_id == sample_user.id)
        )
    ).cursor == "v1"
    cycle = await db.scalar(select(MenstrualCycle))
    assert (cycle.source_kind, cycle.source_record_id) == ("health_connect", "period-1")
    workout = await db.scalar(select(PhysicalFitnessLog))
    assert (workout.source_kind, workout.source_record_id, workout.duration_minutes) == (
        "health_connect",
        "workout-1",
        30,
    )
    # UTC storage plus a `Z` API value lets the browser render the phone's local time.
    assert workout.started_at == datetime(2026, 8, 4, 2, 30)
    activity = await db.scalar(select(HealthConnectDailyActivity))
    assert (activity.date, activity.steps, activity.active_calories_burned) == (
        date(2026, 8, 4),
        8123,
        456.7,
    )


async def test_sync_rejects_bad_batch_without_partial_writes(client, db, sample_user):
    credential = "device-test-value"
    device = WellbeingDevice(
        user_id=sample_user.id,
        name="Pixel",
        token_hash=bcrypt.hashpw(credential.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    response = await client.post(
        "/api/health-connect/sync",
        headers={"Authorization": f"Bearer {device.id}.{credential}"},
        json={
            "cursor": "v2",
            "periods": [
                {"source_id": "period-2", "start_date": "2026-08-01", "end_date": "2026-08-05"}
            ],
            "workouts": [
                {
                    "source_id": "bad",
                    "date": "2026-08-04",
                    "start_time": "2026-08-04T08:00:00",
                    "end_time": "2026-08-04T08:00:00",
                    "workout_type": "run",
                }
            ],
        },
    )
    assert response.status_code == 422
    from app.domains.health.models import MenstrualCycle

    assert await db.scalar(select(MenstrualCycle)) is None


async def test_imported_workout_cannot_be_changed_or_deleted_by_manual_routes(client, db):
    registration = await client.post(
        "/api/auth/register", json={"email": "imported@e.com", "password": "p", "name": "Imported"}
    )
    user_id = registration.json()["user"]["id"]
    from app.domains.fitness.models import PhysicalFitnessLog

    workout = PhysicalFitnessLog(
        user_id=user_id,
        date=date(2026, 8, 4),
        log_type="workout",
        status="confirmed",
        source_kind="health_connect",
        source_record_id="workout-immutable",
    )
    db.add(workout)
    await db.flush()
    headers = {"Authorization": f"Bearer {registration.json()['token']}"}
    assert (
        await client.patch(
            f"/api/fitness/logs/{workout.id}", headers=headers, json={"notes": "edited"}
        )
    ).status_code == 409
    assert (
        await client.delete(f"/api/fitness/logs/{workout.id}", headers=headers)
    ).status_code == 409


async def test_dashboard_includes_imported_steps_and_source_label(db, sample_user):
    from app.domains.fitness.dashboard import build_dashboard
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.health_connect.models import HealthConnectDailyActivity

    db.add(
        HealthConnectDailyActivity(
            user_id=sample_user.id, date=date(2026, 8, 4), steps=8123, source_label="Health Connect"
        )
    )
    db.add(
        PhysicalFitnessLog(
            user_id=sample_user.id,
            date=date(2026, 8, 4),
            log_type="workout",
            exercise_name="running",
            status="confirmed",
            source_kind="health_connect",
            source_record_id="workout-dashboard",
            source_label="Health Connect",
        )
    )
    await db.flush()

    dashboard = await build_dashboard(db, sample_user.id, date(2026, 8, 4))

    assert dashboard["activity"] == {
        "steps": 8123,
        "active_calories_burned": None,
        "source_label": "Health Connect",
    }
    assert dashboard["activity_burn"] == 324.9
    assert dashboard["workouts"][0]["source_kind"] == "health_connect"
    assert dashboard["workouts"][0]["source_label"] == "Health Connect"


async def test_dashboard_credits_health_connect_activity_plus_jarvis_only_workouts(db, sample_user):
    from app.domains.fitness.dashboard import build_dashboard
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.health_connect.models import HealthConnectDailyActivity

    day = date(2026, 8, 4)
    db.add(
        HealthConnectDailyActivity(
            user_id=sample_user.id,
            date=day,
            steps=8123,
            active_calories_burned=300,
            source_label="Health Connect",
        )
    )
    db.add_all(
        [
            PhysicalFitnessLog(
                user_id=sample_user.id,
                date=day,
                log_type="swimming",
                calories_burned=450,
                status="confirmed",
            ),
            PhysicalFitnessLog(
                user_id=sample_user.id,
                date=day,
                log_type="workout",
                calories_burned=200,
                status="confirmed",
                source_kind="health_connect",
                source_record_id="already-in-active-calories",
            ),
        ]
    )
    await db.flush()

    dashboard = await build_dashboard(db, sample_user.id, day)

    assert dashboard["activity_burn"] == 750
    assert dashboard["workout"]["calories_burned"] == 650
    assert dashboard["activity"]["active_calories_burned"] == 300


async def test_disconnect_rejects_later_device_sync(client, db):
    registration = await client.post(
        "/api/auth/register",
        json={"email": "disconnect@e.com", "password": "p", "name": "Disconnect"},
    )
    credential = "device-test-value"
    device = WellbeingDevice(
        user_id=registration.json()["user"]["id"],
        name="Pixel",
        token_hash=bcrypt.hashpw(credential.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    headers = {"Authorization": f"Bearer {registration.json()['token']}"}
    assert (await client.post("/api/health-connect/disconnect", headers=headers)).status_code == 200

    response = await client.post(
        "/api/health-connect/sync",
        headers={"Authorization": f"Bearer {device.id}.{credential}"},
        json={
            "cursor": "after-disconnect",
            "periods": [
                {
                    "source_id": "rejected-period",
                    "start_date": "2026-08-01",
                    "end_date": "2026-08-05",
                }
            ],
        },
    )

    assert response.status_code == 409
    from app.domains.health.models import MenstrualCycle

    assert await db.scalar(select(MenstrualCycle)) is None


async def test_rail_estimate_uses_history_outside_requested_range(client, db):
    registration = await client.post(
        "/api/auth/register", json={"email": "rail@e.com", "password": "p", "name": "Rail"}
    )
    user_id = registration.json()["user"]["id"]
    from app.domains.health.models import MenstrualCycle

    db.add_all(
        [
            MenstrualCycle(
                user_id=user_id,
                source_record_id="old-1",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 5),
            ),
            MenstrualCycle(
                user_id=user_id,
                source_record_id="old-2",
                start_date=date(2026, 1, 29),
                end_date=date(2026, 2, 2),
            ),
        ]
    )
    await db.flush()

    response = await client.get(
        "/api/health-connect/rail?date_from=2026-02-20&date_to=2026-02-25",
        headers={"Authorization": f"Bearer {registration.json()['token']}"},
    )

    assert response.status_code == 200
    assert response.json()["recorded"] == []
    assert response.json()["estimate"]["start_date"] == "2026-02-26"


async def test_dashboard_exposes_imported_workout_started_at(db, sample_user):
    from app.domains.fitness.dashboard import build_dashboard
    from app.domains.fitness.models import PhysicalFitnessLog

    db.add(
        PhysicalFitnessLog(
            user_id=sample_user.id,
            date=date(2026, 8, 4),
            log_type="workout",
            status="confirmed",
            source_kind="health_connect",
            source_record_id="workout-started-at",
            started_at=datetime(2026, 8, 4, 8, 15),
        )
    )
    await db.flush()

    dashboard = await build_dashboard(db, sample_user.id, date(2026, 8, 4))

    assert dashboard["workouts"][0]["started_at"] == "2026-08-04T08:15:00Z"
