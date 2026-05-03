import json
from unittest.mock import AsyncMock, patch

import pytest


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_save_creates_entry(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["input_source_id"] is not None
    assert data["saved_at"] is not None


async def test_save_upserts_same_date(client, auth_headers):
    r1 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    r2 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Updated draft."},
    )
    assert r1.json()["input_source_id"] == r2.json()["input_source_id"]


async def test_get_entry(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Today was productive."},
    )
    res = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["text"] == "Today was productive."
    assert res.json()["date"] == "2026-05-01"
    assert res.json()["extraction_status"] == "pending"


async def test_get_entry_not_found(client, auth_headers):
    res = await client.get("/api/journal/2026-01-01", headers=auth_headers)
    assert res.status_code == 404


async def test_list_recent(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Day 1"},
    )
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Day 2"},
    )
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Day 3"},
    )
    res = await client.get("/api/journal/recent?days=2", headers=auth_headers)
    assert res.status_code == 200
    entries = res.json()
    assert len(entries) == 2
    assert entries[0]["date"] == "2026-05-03"
    assert entries[1]["date"] == "2026-05-02"


async def test_journal_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1 journal"})
    await client.put("/api/journal/2026-05-01", headers=h2, json={"text": "U2 journal"})

    e1 = await client.get("/api/journal/2026-05-01", headers=h1)
    e2 = await client.get("/api/journal/2026-05-01", headers=h2)
    assert e1.json()["text"] == "U1 journal"
    assert e2.json()["text"] == "U2 journal"


async def test_extract_creates_suggestions(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Went for a run. Need to call amma."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": True,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                },
                {
                    "type": "workout",
                    "body_text": "Went for a run",
                    "parsed_data": {"log_type": "workout"},
                    "goal_id": None,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 2


async def test_extract_without_entry_returns_404(client, auth_headers):
    res = await client.post("/api/journal/2026-01-01/extract", headers=auth_headers)
    assert res.status_code == 404


async def test_re_extract_dismisses_old_suggestions(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    extract_one = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                },
            ]
        }
    )
    triage_true = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )

    call_count = 0

    async def mock_calls(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count % 2 == 1:
            return _mock_llm_response(triage_true)
        return _mock_llm_response(extract_one)

    with patch("app.ai.llm.acompletion", side_effect=mock_calls):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)
        count1 = await client.get("/api/suggestions/count", headers=auth_headers)
        assert count1.json()["count"] == 1

        call_count = 0
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)
        count2 = await client.get("/api/suggestions/count", headers=auth_headers)
        assert count2.json()["count"] == 1  # still 1, not 2


async def test_extract_sets_extraction_status(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    entry = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert entry.json()["extraction_status"] == "extracted"


async def test_list_entry_dates(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Mon"})
    await client.put("/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wed"})
    await client.put("/api/journal/2026-05-02", headers=auth_headers, json={"text": "Fri"})

    res = await client.get(
        "/api/journal/dates?from_date=2026-04-28&to_date=2026-05-02",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == ["2026-04-28", "2026-04-30", "2026-05-02"]


async def test_list_entry_dates_empty_range(client, auth_headers):
    res = await client.get(
        "/api/journal/dates?from_date=2026-01-01&to_date=2026-01-07",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == []


async def test_list_entry_dates_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "dates1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "dates2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1"})
    await client.put("/api/journal/2026-05-02", headers=h2, json={"text": "U2"})

    res1 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h1
    )
    res2 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h2
    )
    assert res1.json()["dates"] == ["2026-05-01"]
    assert res2.json()["dates"] == ["2026-05-02"]


async def test_extraction_routes_reflection_to_goal_progress(client, auth_headers):
    """A reflective journal entry about goal progress should NOT create a task suggestion."""
    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    goal_id = goal_res.json()["id"]

    # Save journal entry
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={
            "text": "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2"
        },
    )

    # Mock LLM to return goal_progress + sleep (NOT task)
    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
            "has_goal_progress": True,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "goal_progress",
                    "body_text": "Made lovely progress on Jarvis today",
                    "parsed_data": {"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
                    "goal_id": goal_id,
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-02/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    # Verify suggestions: should have goal_progress and sleep, NOT task
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    types = [s["type"] for s in suggestions.json()]
    assert "goal_progress" in types
    assert "sleep" in types
    assert "task" not in types
