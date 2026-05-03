import json
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_today_returns_narration(client, auth_headers):
    narration_json = json.dumps(
        {
            "greeting": "Good evening, Test.",
            "narration": "A quiet day so far.",
            "affirmation": "That's alright.",
            "question": "What are you carrying from today?",
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(narration_json)):
        res = await client.get("/api/narration/today", headers=auth_headers)

    assert res.status_code == 200
    data = res.json()
    assert data["greeting"] == "Good evening, Test."
    assert data["narration"] == "A quiet day so far."
    assert data["affirmation"] == "That's alright."
    assert data["question"] == "What are you carrying from today?"
    assert isinstance(data["tending"], list)


async def test_today_includes_tending_goals(client, auth_headers):
    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Ship Jarvis", "category": "career"},
    )
    goal_id = goal_res.json()["id"]

    # Create a confirmed task linked to the goal
    task_res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Fix auth bug", "goal_id": goal_id},
    )
    task_id = task_res.json()["id"]

    # Update task to confirmed status
    await client.patch(
        f"/api/tasks/{task_id}",
        headers=auth_headers,
        json={"status": "confirmed"},
    )

    narration_json = json.dumps(
        {
            "greeting": "Good evening, Test.",
            "narration": "You worked on Ship Jarvis today.",
            "affirmation": "That's a good amount of day.",
            "question": "What are you carrying?",
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(narration_json)):
        res = await client.get("/api/narration/today", headers=auth_headers)

    assert res.status_code == 200
    tending = res.json()["tending"]
    assert len(tending) >= 1
    assert tending[0]["goal_name"] == "Ship Jarvis"


async def test_today_includes_goal_progress_in_tending(client, auth_headers):
    from datetime import date

    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    goal_id = goal_res.json()["id"]

    # Create a goal progress entry via the API
    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=auth_headers,
        json={"note": "Made lovely progress today", "sentiment": 5, "date": str(date.today())},
    )

    narration_json = json.dumps(
        {
            "greeting": "Good evening, Test.",
            "narration": "You touched your Jarvis goal today.",
            "affirmation": "Momentum is its own reward.",
            "question": "What's the next piece you want to shape?",
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(narration_json)):
        res = await client.get("/api/narration/today", headers=auth_headers)

    assert res.status_code == 200
    tending = res.json()["tending"]
    assert len(tending) >= 1
    assert tending[0]["goal_name"] == "Build Jarvis"
    assert (
        "progress" in tending[0]["effort_summary"].lower()
        or "update" in tending[0]["effort_summary"].lower()
    )
