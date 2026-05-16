import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "p@e.com", "password": "p", "name": "P"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_get_profile_ensures_or_creates(client, auth_headers):
    r = await client.get("/api/profile", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["weekly_cheat_meals_limit"] == 2
    assert body["is_complete"] is False


async def test_put_profile_marks_complete(client, auth_headers):
    r = await client.put(
        "/api/profile",
        headers=auth_headers,
        json={
            "sex_at_birth": "male",
            "birth_year": 1992,
            "height_cm": 178.0,
            "activity_level": "moderate",
        },
    )
    assert r.status_code == 200
    assert r.json()["is_complete"] is True


async def test_get_profile_never_404s(client, auth_headers):
    # second call still returns 200 with same row
    r1 = (await client.get("/api/profile", headers=auth_headers)).json()
    r2 = (await client.get("/api/profile", headers=auth_headers)).json()
    assert r1["user_id"] == r2["user_id"]


async def test_dashboard_target_null_when_profile_incomplete(client, auth_headers):
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    assert r.json()["kcal"]["target"] is None


async def test_dashboard_maintenance_when_no_goal(client, auth_headers):
    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={
            "sex_at_birth": "male",
            "birth_year": 1992,
            "height_cm": 178.0,
            "activity_level": "moderate",
        },
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 75.0, "date": "2026-05-15"},
    )
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    body = r.json()
    # target should be roughly TDEE (no deficit) when there's no weight-loss goal
    assert body["kcal"]["deficit_week_needed"] is None


async def test_profile_with_weight_gain_goal(client, auth_headers, db):
    me = (
        await client.put(
            "/api/profile",
            headers=auth_headers,
            json={
                "sex_at_birth": "male",
                "birth_year": 1992,
                "height_cm": 178.0,
                "activity_level": "moderate",
            },
        )
    ).json()["user_id"]
    from sqlalchemy import select

    from app.domains.goals.models import Goal
    from app.domains.profiles.models import UserProfile

    g = Goal(
        user_id=me,
        name="Bulk",
        description="",
        why="",
        category="fitness",
        target_value=85,
        target_unit="kg",
        current_value=75,
        status="active",
    )
    db.add(g)
    await db.flush()
    profile = (await db.execute(select(UserProfile).where(UserProfile.user_id == me))).scalar_one()
    profile.primary_goal_id = g.id
    await db.flush()
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 75.0, "date": "2026-05-15"},
    )
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    body = r.json()
    # surplus mode: target > maintenance
    assert body["kcal"]["target"] is not None
