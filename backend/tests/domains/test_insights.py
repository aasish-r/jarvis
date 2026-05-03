from datetime import date, timedelta

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "insight@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _create_task(client, headers, **overrides):
    payload = {"title": "Test task", **overrides}
    res = await client.post("/api/tasks", headers=headers, json=payload)
    assert res.status_code == 200
    return res.json()


async def test_deferral_streak_insight(client, auth_headers):
    today = str(date.today())
    task = await _create_task(client, auth_headers, title="Call dentist", scheduled_date=today)
    tid = task["id"]
    for _ in range(4):
        await client.post(f"/api/tasks/{tid}/defer", headers=auth_headers)

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    deferral = [i for i in insights if i["type"] == "deferral_streak"]
    assert len(deferral) >= 1
    assert deferral[0]["severity"] == "critical"
    assert deferral[0]["task_id"] == tid


async def test_overdue_pressure_insight(client, auth_headers):
    yesterday = str(date.today() - timedelta(days=1))
    today = str(date.today())
    await _create_task(client, auth_headers, title="Overdue 1", scheduled_date=yesterday)
    await _create_task(client, auth_headers, title="Overdue 2", scheduled_date=yesterday)
    await _create_task(client, auth_headers, title="Overdue 3", scheduled_date=yesterday)

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    overdue = [i for i in insights if i["type"] == "overdue_pressure"]
    assert len(overdue) == 1
    assert overdue[0]["severity"] == "critical"


async def test_capacity_warning_insight(client, auth_headers):
    today = str(date.today())
    for i in range(4):
        await _create_task(
            client,
            auth_headers,
            title=f"Big task {i}",
            scheduled_date=today,
            estimated_minutes=120,
        )

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    capacity = [i for i in insights if i["type"] == "capacity_warning"]
    assert len(capacity) >= 1
    assert capacity[0]["severity"] == "critical"


async def test_goal_neglect_insight(client, auth_headers, db):
    today = str(date.today())
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Get fit", "category": "fitness"},
    )
    assert goal_res.status_code == 200

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    neglect = [i for i in insights if i["type"] == "goal_neglect"]
    assert len(neglect) >= 1
    assert "Get fit" in neglect[0]["message"]


async def test_empty_backlog_returns_no_insights(client, auth_headers):
    today = str(date.today())
    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    assert res.json() == []
