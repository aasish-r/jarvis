from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.inputs.service import create_input_source
from app.domains.fitness.calories import credited_activity_burn, estimate_calories
from app.domains.fitness.met_models import ExerciseMetValue
from app.domains.fitness.met_seed import seed_met_values
from app.domains.fitness.met_service import lookup_met
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import get_current_weight_kg, upsert_weight
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import _materialize_fitness


@pytest.fixture
async def user_with_token(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "c@e.com", "password": "p", "name": "C"},
    )
    body = res.json()
    return {"id": body["user"]["id"], "token": body["token"]}


@pytest.fixture
async def user_id(user_with_token):
    return user_with_token["id"]


@pytest.fixture
async def auth_headers(user_with_token):
    return {"Authorization": f"Bearer {user_with_token['token']}"}


async def test_get_current_weight_returns_none_when_no_logs(db, user_id):
    assert await get_current_weight_kg(db, user_id) is None


async def test_get_current_weight_returns_most_recent(db, user_id):
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 1))
    await upsert_weight(db, user_id, 72.0, date(2026, 5, 10))
    await upsert_weight(db, user_id, 71.0, date(2026, 5, 5))
    assert await get_current_weight_kg(db, user_id) == 72.0


async def test_lookup_met_table_hit_seed(db):
    await seed_met_values(db)
    met, source = await lookup_met(db, "running", user_id="u")
    assert met == 9.8
    assert source == "table"


async def test_lookup_met_normalizes_key(db):
    await seed_met_values(db)
    met, source = await lookup_met(db, "  Running  ", user_id="u")
    assert met == 9.8
    assert source == "table"


async def test_lookup_met_ai_fallback_caches(db, user_id):
    # Empty table — no seed call.
    with patch("app.domains.fitness.met_service.get_llm_client") as mock_client:
        instance = mock_client.return_value
        instance.complete = AsyncMock(return_value="6.5")
        met, source = await lookup_met(db, "underwater basket weaving", user_id=user_id)
    assert met == 6.5
    assert source == "ai_fallback"
    row = (
        await db.execute(
            select(ExerciseMetValue).where(
                ExerciseMetValue.exercise_key == "underwater basket weaving"
            )
        )
    ).scalar_one()
    assert row.source == "ai"
    assert row.met == 6.5


async def test_lookup_met_ai_cached_after_first_fallback(db, user_id):
    db.add(ExerciseMetValue(exercise_key="paddleboarding", met=6.0, source="ai"))
    await db.flush()
    met, source = await lookup_met(db, "paddleboarding", user_id=user_id)
    assert met == 6.0
    assert source == "ai_cached"


async def test_lookup_met_ai_returns_garbage(db, user_id):
    with patch("app.domains.fitness.met_service.get_llm_client") as mock_client:
        instance = mock_client.return_value
        instance.complete = AsyncMock(return_value="banana")
        met, source = await lookup_met(db, "wibbling", user_id=user_id)
    assert met is None
    assert source is None
    row = (
        await db.execute(
            select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == "wibbling")
        )
    ).scalar_one_or_none()
    assert row is None


async def test_lookup_met_ai_returns_out_of_range(db, user_id):
    with patch("app.domains.fitness.met_service.get_llm_client") as mock_client:
        instance = mock_client.return_value
        instance.complete = AsyncMock(return_value="50")
        met, source = await lookup_met(db, "lava bathing", user_id=user_id)
    assert met is None
    assert source is None


def _make_log(**overrides) -> PhysicalFitnessLog:
    defaults = dict(
        user_id="u",
        date=date(2026, 5, 16),
        log_type="workout",
        exercise_name="running",
        duration_minutes=30,
    )
    defaults.update(overrides)
    return PhysicalFitnessLog(**defaults)


async def test_estimate_calories_happy_path(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(user_id=user_id)

    cals, meta = await estimate_calories(db, user_id, log)

    # 9.8 MET * 70 kg * 0.5 h = 343.0
    assert cals == 343.0
    assert meta["met"] == 9.8
    assert meta["source"] == "table"


async def test_estimate_calories_no_duration(db, user_id):
    log = _make_log(user_id=user_id, duration_minutes=None)
    cals, meta = await estimate_calories(db, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_duration"
    assert meta["reason"] == "no_duration"


async def test_estimate_calories_zero_duration(db, user_id):
    log = _make_log(user_id=user_id, duration_minutes=0)
    cals, meta = await estimate_calories(db, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_duration"


async def test_estimate_calories_no_weight(db, user_id):
    await seed_met_values(db)
    log = _make_log(user_id=user_id)
    cals, meta = await estimate_calories(db, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_weight"


async def test_estimate_calories_no_met(db, user_id):
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(user_id=user_id, exercise_name="invented sport")
    with patch("app.domains.fitness.met_service.get_llm_client") as mock_client:
        mock_client.return_value.complete = AsyncMock(return_value="nope")
        cals, meta = await estimate_calories(db, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_met"


async def test_estimate_calories_derives_duration_from_steps(db, user_id):
    """Steps-only walks (no duration_minutes) get a derived duration so
    calories and the heatmap aren't silently zero. 1500 steps at 100 spm =
    15 min × 3.5 MET × 70 kg × 0.25h = 61.25 kcal, source=steps_derived."""
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(
        user_id=user_id,
        exercise_name="walking",
        duration_minutes=None,
        value=1500.0,
        unit="steps",
    )
    cals, meta = await estimate_calories(db, user_id, log)
    # 3.5 * 70 * (15/60) = 61.25, rounded with banker's rounding → 61.2
    assert cals == 61.2
    assert meta["met"] == 3.5
    assert meta["source"] == "steps_derived"


async def test_estimate_calories_explicit_duration_beats_steps(db, user_id):
    """If both duration_minutes and step value are set, explicit duration wins
    and source falls back to the MET source — not 'steps_derived'."""
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(
        user_id=user_id,
        exercise_name="walking",
        duration_minutes=30,
        value=1500.0,
        unit="steps",
    )
    cals, meta = await estimate_calories(db, user_id, log)
    # 3.5 * 70 * 0.5 = 122.5
    assert cals == 122.5
    assert meta["source"] == "table"


async def test_estimate_calories_zero_steps_no_calories(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(
        user_id=user_id,
        exercise_name="walking",
        duration_minutes=None,
        value=0,
        unit="steps",
    )
    cals, meta = await estimate_calories(db, user_id, log)
    assert cals is None


def test_credited_activity_burn_estimates_steps_without_health_connect_calories():
    """Removing the step fallback would make Health Connect steps report zero burn."""
    assert credited_activity_burn(None, [], steps=4000) == 160


async def test_estimate_calories_uses_log_type_when_no_exercise_name(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    log = _make_log(user_id=user_id, exercise_name=None, log_type="yoga")
    cals, meta = await estimate_calories(db, user_id, log)
    # 2.5 * 70 * 0.5 = 87.5
    assert cals == 87.5
    assert meta["source"] == "table"


async def test_create_fitness_log_populates_calories(client, auth_headers, db, user_id):
    # Seed MET + log a weight first.
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))

    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["calories_burned"] == 343.0
    assert body["met_value"] == 9.8
    assert body["calorie_source"] == "table"


async def test_create_fitness_log_no_weight_no_calories(client, auth_headers, db):
    # No WeightLog -> calories null
    await seed_met_values(db)
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    assert res.status_code == 200
    assert res.json()["calories_burned"] is None
    assert res.json()["calorie_source"] is None


async def test_update_recomputes_on_duration_change(client, auth_headers, db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    lid = res.json()["id"]
    upd = await client.patch(
        f"/api/fitness/logs/{lid}",
        headers=auth_headers,
        json={"duration_minutes": 60},
    )
    assert upd.status_code == 200
    # 9.8 * 70 * 1.0 = 686.0
    assert upd.json()["calories_burned"] == 686.0


async def test_update_recomputes_on_exercise_change(client, auth_headers, db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    lid = res.json()["id"]
    upd = await client.patch(
        f"/api/fitness/logs/{lid}",
        headers=auth_headers,
        json={"exercise_name": "yoga"},
    )
    # 2.5 * 70 * 0.5 = 87.5
    assert upd.json()["calories_burned"] == 87.5
    assert upd.json()["met_value"] == 2.5


async def test_update_does_not_recompute_on_notes_change(client, auth_headers, db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    lid = res.json()["id"]
    original_cals = res.json()["calories_burned"]
    # Change weight in the meantime
    await upsert_weight(db, user_id, 80.0, date(2026, 5, 17))
    upd = await client.patch(
        f"/api/fitness/logs/{lid}",
        headers=auth_headers,
        json={"notes": "felt good"},
    )
    # Calories should NOT have changed despite weight change.
    assert upd.json()["calories_burned"] == original_cals


async def test_materialize_fitness_populates_calories(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    s = Suggestion(
        user_id=user_id,
        type="workout",
        body_text="ran 30 min",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
        status="pending",
    )
    db.add(s)
    await db.flush()
    record = await _materialize_fitness(db, user_id, s)
    assert record.calories_burned == 343.0
    assert record.met_value == 9.8
    assert record.calorie_source == "table"


async def test_materialize_fitness_uses_input_source_date_when_parsed_date_missing(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    source = await create_input_source(
        db,
        user_id,
        {
            "type": "journal",
            "content": "Backfilled workout",
            "date": date(2026, 5, 10),
        },
    )
    s = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="workout",
        body_text="ran 30 min",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
        status="pending",
    )
    db.add(s)
    await db.flush()
    record = await _materialize_fitness(db, user_id, s)
    assert record.date == date(2026, 5, 10)


async def test_materialize_fitness_prefers_parsed_date_over_input_source_date(db, user_id):
    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))
    source = await create_input_source(
        db,
        user_id,
        {
            "type": "fitness_page",
            "content": "Logged on May 10, said yesterday",
            "date": date(2026, 5, 10),
        },
    )
    s = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="workout",
        body_text="Yesterday I ran 30 min",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
            "date": "2026-05-09",
        },
        status="pending",
    )
    db.add(s)
    await db.flush()
    record = await _materialize_fitness(db, user_id, s)
    assert record.date == date(2026, 5, 9)


async def test_capture_workout_includes_calorie_preview(client, auth_headers, db, user_id):
    from app.ai.schemas import ExtractedItem
    from app.domains.fitness.models import PhysicalFitnessLog

    await seed_met_values(db)
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 16))

    fake = AsyncMock()
    fake.run = AsyncMock(
        return_value=type(
            "R",
            (),
            {
                "items": [
                    ExtractedItem(
                        type="workout",
                        body_text="ran 30 min",
                        parsed_data={
                            "log_type": "workout",
                            "exercise_name": "running",
                            "duration_minutes": 30,
                        },
                        confidence=0.9,
                    )
                ],
            },
        )()
    )
    with patch("app.domains.fitness.capture.ExtractionEngine", return_value=fake):
        res = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "ran 30 min", "source_type": "fitness_page"},
        )
    assert res.status_code == 200
    assert res.json()["suggestions"] == []
    saved = res.json()["saved"]
    assert saved[0]["table"] == "fitness"
    workout = await db.get(PhysicalFitnessLog, saved[0]["id"])
    assert workout.calories_burned == 343.0
    assert workout.met_value == 9.8
    assert workout.calorie_source == "table"


async def test_preview_calories_short_circuits_on_user_declared(db, user_id):
    """When parsed_data has calories_burned_user_declared, preview returns it directly
    without consulting MET tables or weight."""
    from app.domains.fitness.calories import preview_calories_from_parsed

    parsed = {
        "log_type": "workout",
        "exercise_name": "yoga",
        "calories_burned_user_declared": 250,
        # No duration_minutes, no weight set — would normally yield None.
    }
    out = await preview_calories_from_parsed(db, user_id, parsed)
    assert out["calories_burned"] == 250
    assert out["met_value"] is None
    assert out["calorie_source"] == "user_declared"


async def test_preview_calories_uses_met_when_no_user_declared(db, user_id):
    """Regression: existing MET path still runs when no user-declared kcal."""
    from app.domains.fitness.calories import preview_calories_from_parsed

    parsed = {
        "log_type": "workout",
        "exercise_name": "yoga",
        "duration_minutes": 30,
    }
    out = await preview_calories_from_parsed(db, user_id, parsed)
    # Without weight set, calories_burned will be None — but calorie_source must not be user_declared.
    assert out.get("calorie_source") != "user_declared"
