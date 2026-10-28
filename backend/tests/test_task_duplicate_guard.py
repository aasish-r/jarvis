"""Task creation must surface an existing same-intent task before duplicating it.

Both user-facing call sites are covered here: the REST create route behind the
Tasks UI (409 with the matches, retried with ``confirm_similar``) and the
Assistant's ``tasks.create`` capability (``needs_clarification`` output, retried
with ``confirm_similar``). Both now ask through the one tasks creation service
(``domains/tasks/creation.py``); the semantic seam itself is tested in
``tests/ai/test_task_similarity.py`` and here it is stubbed at that one service.
"""

from datetime import date

import pytest
from sqlalchemy import func, select

import app.domains.tasks.creation as task_creation
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput
from app.ai.task_similarity import SimilarTaskSummary
from app.domains.tasks.models import Task


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "dup@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Dup",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _match(**overrides) -> list[SimilarTaskSummary]:
    return [
        SimilarTaskSummary(
            id=overrides.get("id", "existing-task"),
            reference_number=overrides.get("reference_number", 1116),
            title=overrides.get("title", "Finalise maid"),
            status=overrides.get("status", "confirmed"),
        )
    ]


async def _task_count(db) -> int:
    return await db.scalar(select(func.count()).select_from(Task))


# --- REST create route (Tasks UI) -------------------------------------------


async def test_create_returns_409_with_the_matching_task(client, auth_headers, db, monkeypatch):
    async def fake_find(*args, **kwargs):
        return _match()

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)

    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})

    assert res.status_code == 409
    detail = res.json()["detail"]
    assert detail["code"] == "similar_tasks"
    assert detail["tasks"][0]["reference_number"] == 1116
    assert detail["tasks"][0]["title"] == "Finalise maid"
    assert await _task_count(db) == 0


async def test_confirm_similar_creates_the_task_anyway(client, auth_headers, db, monkeypatch):
    async def fake_find(*args, **kwargs):
        return _match()

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)

    res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Finalise maid", "confirm_similar": True},
    )

    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Finalise maid"
    assert await _task_count(db) == 1


async def test_unrelated_title_creates_without_a_confirmation(client, auth_headers, db):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Buy paint"})

    assert res.status_code == 200, res.text
    assert await _task_count(db) == 1


async def test_confirm_similar_is_not_a_task_column(client, auth_headers, db, monkeypatch):
    async def fake_find(*args, **kwargs):
        return []

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)

    res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Finalise maid", "confirm_similar": True},
    )

    assert res.status_code == 200, res.text
    task = await db.get(Task, res.json()["id"])
    assert not hasattr(task, "confirm_similar")


# --- Assistant capability (chat) --------------------------------------------


def _context(db, user_id: str) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user_id, today=date.today())


async def test_capability_does_not_create_and_returns_the_match(db, sample_user, monkeypatch):
    async def fake_find(*args, **kwargs):
        return _match()

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(
        _context(db, sample_user.id), CreateTaskInput(title="Finalise maid")
    )

    assert result.output["needs_clarification"] is True
    assert result.output["similar_tasks"][0]["reference_number"] == 1116
    assert "Finalise maid" in result.output["question"]
    assert result.undo is None
    assert await _task_count(db) == 0


async def test_capability_creates_after_the_user_confirms(db, sample_user, monkeypatch):
    async def fake_find(*args, **kwargs):
        return _match()

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(
        _context(db, sample_user.id),
        CreateTaskInput(title="Finalise maid", confirm_similar=True),
    )

    assert result.output["task_id"]
    assert result.output["needs_clarification"] is False
    assert result.undo is not None
    assert result.undo.capability == "tasks.delete"
    assert await _task_count(db) == 1


async def test_capability_creates_when_nothing_is_similar(db, sample_user):
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(_context(db, sample_user.id), CreateTaskInput(title="Buy paint"))

    assert result.output["task_id"]
    assert result.output["similar_tasks"] == []
    assert await _task_count(db) == 1


async def test_capability_resolves_the_similarity_client_through_the_context(
    db, sample_user, monkeypatch
):
    """ADR-0010: the nested model call uses the Capability's injected client."""
    from app.config import settings

    seen: dict = {}
    factory_client = object()

    def factory(alias):
        seen["alias"] = alias
        return factory_client

    async def fake_find(*args, **kwargs):
        seen["llm"] = kwargs.get("llm")
        return []

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    capability = build_default_registry().get("tasks.create")
    context = CapabilityContext(
        db=db,
        user_id=sample_user.id,
        today=date.today(),
        llm_factory=factory,
    )

    await capability.run(context, CreateTaskInput(title="Buy paint"))

    assert seen["alias"] == settings.simple_model
    assert seen["llm"] is factory_client
