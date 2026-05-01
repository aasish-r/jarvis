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


SUMMARY_JSON = json.dumps(
    {
        "narrative": "A steady week of building.",
        "patterns": [{"observation": "Late nights 3 times", "domain": "sleep"}],
        "wins": ["Shipped auth system", "Ran twice"],
        "promises": [{"text": "Bed by 11", "source_date": "2026-04-27"}],
        "reflection_question": "What would make next week feel lighter?",
    }
)


async def test_generate_summary(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Monday entry"})
    await client.put(
        "/api/journal/2026-04-29", headers=auth_headers, json={"text": "Tuesday entry"}
    )
    await client.put(
        "/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wednesday entry"}
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        res = await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["narrative"] == "A steady week of building."
    assert len(data["patterns"]) == 1
    assert len(data["wins"]) == 2
    assert data["reflection_question"] is not None


async def test_get_summary_by_week(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary?week=2026-04-28", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["narrative"] == "A steady week of building."


async def test_get_latest_summary(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary/latest", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["week_start"] == "2026-04-28"


async def test_get_summary_not_found(client, auth_headers):
    res = await client.get("/api/weekly-summary?week=2020-01-06", headers=auth_headers)
    assert res.status_code == 404


async def test_regenerate_replaces_existing(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    updated_json = json.dumps(
        {
            "narrative": "Updated narrative.",
            "patterns": [],
            "wins": None,
            "promises": [],
            "reflection_question": "What now?",
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(updated_json)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary?week=2026-04-28", headers=auth_headers)
    assert res.json()["narrative"] == "Updated narrative."
