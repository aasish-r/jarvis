from datetime import date
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "plan@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_plan_week_endpoint_exists(client, auth_headers):
    today = str(date.today())
    mock_result = {
        "week_summary": "Front-loaded deadlines.",
        "arrangements": [
            {
                "task_id": "fake-id",
                "suggested_date": today,
                "suggested_time": "09:00",
                "reasoning": "overdue",
            }
        ],
    }
    with patch("app.domains.tasks.router.WeekPlanner") as MockPlanner:
        instance = MockPlanner.return_value
        instance.plan = AsyncMock(return_value=mock_result)

        await client.post(
            "/api/tasks", headers=auth_headers, json={"title": "Test task"}
        )
        res = await client.post(
            f"/api/tasks/plan-week?date={today}", headers=auth_headers
        )
        assert res.status_code == 200
        body = res.json()
        assert "week_summary" in body
        assert "arrangements" in body
        assert body["week_summary"] == "Front-loaded deadlines."


async def test_old_arrange_week_endpoint_removed(client, auth_headers):
    today = str(date.today())
    res = await client.post(
        f"/api/tasks/arrange-week?date={today}", headers=auth_headers
    )
    assert res.status_code in (404, 405)
