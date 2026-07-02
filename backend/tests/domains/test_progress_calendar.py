import pytest


@pytest.fixture
async def auth_headers(client):
    # pragma: allowlist secret
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "alpha@example.com",
            "password": "pass1234",  # pragma: allowlist secret
            "name": "Alpha",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture
async def auth_and_calendar_seed(client):
    # pragma: allowlist secret
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "nova@example.com",
            "password": "pass1234",  # pragma: allowlist secret
            "name": "Nova",
        },
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    parent = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Become unrecognisable in 6 months", "category": "transformation"},
    )
    child = await client.post(
        "/api/goals",
        headers=headers,
        json={
            "name": "Weight reduction",
            "category": "body",
            "parent_goal_id": parent.json()["id"],
        },
    )
    await client.post(
        f"/api/goals/{child.json()['id']}/progress",
        headers=headers,
        json={"note": "Scale moved and the run felt clean", "sentiment": 5, "date": "2026-07-02"},
    )
    return headers, parent.json()["id"]


async def test_transformation_calendar_empty_state(client, auth_headers):
    res = await client.get("/api/progress/transformation-calendar", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["goal"] is None
    assert body["fronts"] == []
    assert body["days"] == []
    assert body["weekly_wins"] == []


async def test_transformation_calendar_blanks_future_days(client, auth_headers):
    body = (
        await client.get(
            "/api/progress/transformation-calendar?start=2099-07-01&end=2099-07-31",
            headers=auth_headers,
        )
    ).json()
    assert body["days"]
    assert all(day["front_ids"] == [] for day in body["days"])
    assert all(day["day_type"] is None for day in body["days"])


async def test_transformation_calendar_uses_parent_goal_and_evidence(
    client, auth_and_calendar_seed
):
    headers, goal_id = auth_and_calendar_seed
    body = (
        await client.get(
            f"/api/progress/transformation-calendar?goal_id={goal_id}&start=2026-07-01&end=2026-07-31",
            headers=headers,
        )
    ).json()
    assert body["goal"]["name"] == "Become unrecognisable in 6 months"
    assert body["fronts"][0]["icon"] in {
        "dumbbell",
        "briefcase",
        "target",
        "book",
        "wallet",
        "flag",
    }
    assert any(day["quality"]["goal_evidence"] for day in body["days"])
