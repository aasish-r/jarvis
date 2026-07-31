import json
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.core.auth.service import decode_token
from app.core.models import User
from app.domains.weekly_summaries.models import WeeklySummary
from app.domains.weekly_summaries.service import generate_if_missing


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


async def seed_weeks(
    db, user_id: str, week_starts: list[date], narrative: str | None = None
) -> None:
    for week_start in week_starts:
        db.add(
            WeeklySummary(
                user_id=user_id,
                week_start=week_start,
                narrative=narrative or f"Reflection for {week_start}",
                patterns=[],
                wins=[],
                promises=[],
                reflection_question="What next?",
                push_level_used=1,
            )
        )
    await db.flush()


async def test_history_returns_newest_three_for_current_user(client, auth_headers, db, sample_user):
    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    await seed_weeks(
        db,
        user_id,
        [date(2026, 7, 13), date(2026, 7, 20), date(2026, 7, 27)],
        narrative="x" * 161,
    )

    response = await client.get("/api/weekly-summary/history", headers=auth_headers)

    assert response.status_code == 200
    history = response.json()
    assert [item["week_start"] for item in history] == ["2026-07-27", "2026-07-20", "2026-07-13"]
    assert history[0]["week_end"] == "2026-08-02"
    assert history[0]["narrative_preview"] == "x" * 160


async def test_history_does_not_return_another_users_summary(client, auth_headers, db, sample_user):
    other = User(email="other@example.com", password_hash="hash", name="Other")
    db.add(other)
    await db.flush()
    await seed_weeks(db, other.id, [date(2026, 7, 27)])

    response = await client.get("/api/weekly-summary/history", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []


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


async def test_generate_if_missing_returns_existing_without_calling_llm(
    db, sample_user, monkeypatch
):
    await seed_weeks(db, sample_user.id, [date(2026, 7, 27)])
    complete = AsyncMock()
    monkeypatch.setattr("app.ai.llm.LiteLLMClient.complete", complete)

    summary, created = await generate_if_missing(db, sample_user.id, date(2026, 7, 27))

    assert summary.week_start == date(2026, 7, 27)
    assert created is False
    complete.assert_not_awaited()
