import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_yesterday_empty(client, auth_headers):
    res = await client.get("/api/widgets/yesterday", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["entry"] is None


async def test_yesterday_with_entry(client, auth_headers):
    from datetime import date, timedelta
    from unittest.mock import AsyncMock, patch

    # The widget uses app.core.time.today() which adjusts for user tz (default IST).
    # Freeze it to UTC date.today() so the journal entry date always matches.
    frozen_today = date.today()
    with patch("app.widgets.yesterday.today", new=AsyncMock(return_value=frozen_today)):
        yesterday = (frozen_today - timedelta(days=1)).isoformat()
        await client.put(
            f"/api/journal/{yesterday}",
            headers=auth_headers,
            json={"text": "Yesterday was great."},
        )
        res = await client.get("/api/widgets/yesterday", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["entry"]["text"] == "Yesterday was great."


async def test_open_loops(client, auth_headers):
    res = await client.get("/api/widgets/open-loops", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["tasks"], list)


async def test_patterns(client, auth_headers):
    res = await client.get("/api/widgets/patterns", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["patterns"], list)


async def test_body_today(client, auth_headers):
    res = await client.get("/api/widgets/body-today", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert "entries" in data
    assert isinstance(data["entries"], list)


async def test_open_goals(client, auth_headers):
    res = await client.get("/api/widgets/open-goals", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["goals"], list)


async def test_momentum(client, auth_headers):
    res = await client.get("/api/widgets/momentum", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["goals"], list)


async def test_streak(client, auth_headers):
    res = await client.get("/api/widgets/streak", headers=auth_headers)
    assert res.status_code == 200
    assert "days_logged" in res.json()
    assert "total_days" in res.json()


async def test_week_question(client, auth_headers):
    res = await client.get("/api/widgets/week-question", headers=auth_headers)
    assert res.status_code == 200
    assert "question" in res.json()


def test_registry_lists_surviving_widgets():
    from app.widgets import registered_widgets

    ids = {w.id for w in registered_widgets()}
    assert ids == {
        "yesterday",
        "open_loops",
        "patterns",
        "body_today",
        "open_goals",
        "momentum",
        "streak",
        "week_question",
        "task_backlog_peek",
        "task_patterns",
        "wellbeing_today",
    }
    assert "jarvis_memory" not in ids
    assert "related_entry" not in ids


def test_registry_derives_url_path_from_id():
    from app.widgets import registered_widgets

    paths = {w.id: w.path for w in registered_widgets()}
    assert paths["open_goals"] == "open-goals"
    assert paths["task_backlog_peek"] == "task-backlog-peek"


def test_registry_rejects_duplicate_ids():
    from app.widgets import registered_widgets
    from app.widgets.registry import WidgetDef, register_widget

    widget = registered_widgets()[0]

    async def fetch(db, user_id):
        return {}

    with pytest.raises(ValueError, match="duplicate widget id"):
        register_widget(WidgetDef(widget.id, fetch))
