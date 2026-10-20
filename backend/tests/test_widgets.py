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


async def test_task_patterns_uses_local_weekday_and_window(db, sample_user):
    """UTC+05:30 regression (#168): completions bucket by local weekday and local window.

    A completion at 2026-06-28 19:30 UTC is Monday 2026-06-29 01:00 IST, and one
    at 2026-06-02 19:00 UTC is Wednesday 2026-06-03 00:30 IST (inside the 28-day
    window that starts at local midnight 2026-06-03). The old code used the UTC
    weekday and a local-date comparison against the UTC datetime, so it reported
    Sunday and dropped the boundary completion.
    """
    from datetime import UTC, date, datetime
    from unittest.mock import AsyncMock, patch

    from app.domains.tasks.models import Task
    from app.widgets import task_patterns

    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    db.add(
        Task(
            user_id=sample_user.id,
            title="Monday morning finish",
            status="done",
            completed_at=datetime(2026, 6, 28, 19, 30, tzinfo=UTC),
        )
    )
    db.add(
        Task(
            user_id=sample_user.id,
            title="Just after local midnight",
            status="done",
            completed_at=datetime(2026, 6, 2, 19, 0, tzinfo=UTC),
        )
    )
    await db.flush()

    with patch(
        "app.widgets.task_patterns.today",
        new=AsyncMock(return_value=date(2026, 7, 1)),
    ):
        payload = await task_patterns.fetch(db, sample_user.id)

    assert payload["completions_by_day"] == {0: 1, 2: 1}
