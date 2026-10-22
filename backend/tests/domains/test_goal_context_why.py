import pytest

from app.domains.goals.models import Goal


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "ctx@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_journal_extraction_builds_context_with_why(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    g = Goal(user_id=user_id, name="G", description="d", why="the reason", category="x")
    db.add(g)
    await db.flush()

    captured = {}

    class FakeEngine:
        def __init__(self, llm):
            pass

        async def run(self, text, goals=None, today=None, *, targets=None, db=None, user_id=None):
            captured["goals"] = goals
            captured["today"] = today

            class R:
                items = []

            return R()

    monkeypatch.setattr("app.domains.journal.service.ExtractionEngine", FakeEngine)

    from datetime import date as DateT

    from app.core.models import InputSource

    entry = InputSource(user_id=user_id, type="journal", content="hi", date=DateT.today())
    db.add(entry)
    await db.flush()

    from app.domains.journal.service import trigger_extraction

    await trigger_extraction(db, user_id, entry)
    assert captured["goals"][0]["why"] == "the reason"


async def test_tasks_parse_builds_context_with_why(client, db, auth_and_user, monkeypatch):
    headers, user_id = auth_and_user
    g = Goal(
        user_id=user_id,
        name="G",
        description="d",
        why="matters to me",
        category="x",
        status="active",
    )
    db.add(g)
    await db.flush()

    captured = {}

    class FakeParser:
        def __init__(self, llm):
            pass

        async def parse(self, text, goals, today):
            captured["goals"] = goals

            from app.ai.schemas import ParsedTask

            return ParsedTask(title="x")

    monkeypatch.setattr("app.domains.tasks.router.TaskParser", FakeParser)

    res = await client.post("/api/tasks/parse", json={"text": "call mom"}, headers=headers)
    assert res.status_code == 200
    assert captured["goals"][0]["why"] == "matters to me"


async def test_reparse_suggestion_builds_context_with_why(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    g = Goal(user_id=user_id, name="G", description="d", why="core reason", category="x")
    db.add(g)
    await db.flush()

    captured = {}

    class FakeEngine:
        def __init__(self, llm):
            pass

        async def reparse(self, text, goals, today=None):
            captured["goals"] = goals
            captured["today"] = today

            from app.ai.schemas import ExtractedItem

            return ExtractedItem(
                type="event", body_text=text, parsed_data={}, goal_id=None, confidence=0.9
            )

    monkeypatch.setattr("app.domains.suggestions.service.ExtractionEngine", FakeEngine)

    from app.domains.suggestions.models import Suggestion

    s = Suggestion(
        user_id=user_id,
        type="event",
        body_text="hi",
        parsed_data={},
        status="pending",
    )
    db.add(s)
    await db.flush()

    from app.domains.suggestions.service import reparse_suggestion

    await reparse_suggestion(db, s, "new text")
    assert captured["goals"][0]["why"] == "core reason"
