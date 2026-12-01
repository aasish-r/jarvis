"""Task creation must surface an existing same-intent task before duplicating it.

Both user-facing call sites are covered here: the REST create route behind the
Tasks UI (409 with the matches, retried with ``confirm_similar``) and the
Assistant's ``tasks.create`` capability (``needs_clarification`` output, retried
with ``confirm_similar``). Both now ask through the one tasks creation service
(``domains/tasks/creation.py``); the semantic seam itself is tested in
``tests/ai/test_task_similarity.py`` and here it is stubbed at that one service.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

import app.domains.tasks.creation as task_creation
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput
from app.ai.task_similarity import SimilarTaskSummary
from app.core.auth.service import create_token
from app.core.time import to_naive_utc
from app.core.time import today as user_today
from app.domains.tasks.models import Task, TaskSeries

#: A fixed user-local afternoon, so "completed N days ago" copy is exact.
# Noon today: the similarity lookback cuts off on the real clock, so a fixed date
# would age the "completed 3 days ago" rows out of the window.
_FROZEN_LOCAL_NOW = datetime.now(ZoneInfo("Asia/Kolkata")).replace(
    hour=12, minute=0, second=0, microsecond=0
)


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


def _freeze_creation_clock(monkeypatch) -> None:
    """Pin the creation service's user-local clock so the context copy is exact."""

    async def frozen_now(_db, _user_id):
        return _FROZEN_LOCAL_NOW

    monkeypatch.setattr(task_creation, "user_now", frozen_now)


def _completed_match(days_ago: int = 3, **overrides) -> SimilarTaskSummary:
    return SimilarTaskSummary(
        id=overrides.get("id", "completed-task"),
        reference_number=overrides.get("reference_number", 1116),
        title=overrides.get("title", "Finalise maid"),
        status=overrides.get("status", "done"),
        completed_at=to_naive_utc(_FROZEN_LOCAL_NOW - timedelta(days=days_ago)),
    )


_COMPLETED_NOTE = "Completed 3 days ago — repeat it or create a new task?"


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

    assert seen["alias"] == settings.task_similarity_model
    assert seen["llm"] is factory_client


# --- Open matches gate; completed matches are context (ADR-0039 amendment) --


async def test_create_with_a_completed_match_creates_and_returns_context(
    client, auth_headers, db, monkeypatch
):
    """An intentional repeat is not friction: the second "Finalise maid" is written."""

    async def fake_find(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    _freeze_creation_clock(monkeypatch)

    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["title"] == "Finalise maid"
    assert body["completed_match"]["reference_number"] == 1116
    assert body["completed_match"]["status"] == "done"
    assert body["completed_match_note"] == _COMPLETED_NOTE
    assert await _task_count(db) == 1


async def test_the_capability_creates_and_reports_a_completed_match_as_context(
    db, sample_user, monkeypatch
):
    async def fake_find(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    _freeze_creation_clock(monkeypatch)
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(
        _context(db, sample_user.id), CreateTaskInput(title="Finalise maid")
    )

    assert result.output["task_id"]
    assert result.output["needs_clarification"] is False
    assert result.output["similar_tasks"] == []
    assert result.output["completed_match"]["reference_number"] == 1116
    assert result.output["completed_match_note"] == _COMPLETED_NOTE
    assert result.undo is not None
    assert await _task_count(db) == 1


async def test_an_open_match_still_gates_when_a_completed_match_also_exists(
    client, auth_headers, db, monkeypatch
):
    """Open work always wins: the same-intent open task is the only blocker shown."""

    async def fake_find(*args, **kwargs):
        return [_match()[0], _completed_match()]

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    _freeze_creation_clock(monkeypatch)

    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})

    assert res.status_code == 409, res.text
    assert [task["status"] for task in res.json()["detail"]["tasks"]] == ["confirmed"]
    assert await _task_count(db) == 0


async def test_a_judge_outage_on_a_completed_exact_title_still_creates(
    client, db, sample_user, monkeypatch
):
    """Never block on outage: the exact-title fallback becomes context, not a gate."""

    class _FailingJudge:
        async def complete(self, *args, **kwargs):
            raise RuntimeError("model down")

    monkeypatch.setattr(task_creation, "get_llm_client", lambda *a, **kw: _FailingJudge())
    _freeze_creation_clock(monkeypatch)
    completed = Task(
        user_id=sample_user.id,
        title="Finalise maid",
        status="done",
        completed_at=to_naive_utc(_FROZEN_LOCAL_NOW - timedelta(days=3)),
    )
    db.add(completed)
    await db.flush()

    res = await client.post(
        "/api/tasks",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
        json={"title": "finalise  MAID"},
    )

    assert res.status_code == 200, res.text
    assert res.json()["completed_match"]["id"] == completed.id
    assert res.json()["completed_match_note"] == _COMPLETED_NOTE
    assert await _task_count(db) == 2


async def test_a_judge_outage_on_an_open_exact_title_still_gates(
    client, db, sample_user, monkeypatch
):
    class _FailingJudge:
        async def complete(self, *args, **kwargs):
            raise RuntimeError("model down")

    monkeypatch.setattr(task_creation, "get_llm_client", lambda *a, **kw: _FailingJudge())
    existing = Task(user_id=sample_user.id, title="Finalise maid", status="confirmed")
    db.add(existing)
    await db.flush()

    res = await client.post(
        "/api/tasks",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
        json={"title": "finalise  MAID"},
    )

    assert res.status_code == 409, res.text
    assert res.json()["detail"]["tasks"][0]["id"] == existing.id
    assert await _task_count(db) == 1


async def test_the_completed_match_stays_reopenable_through_the_existing_route(
    client, db, sample_user, monkeypatch
):
    """The context offers reopening, and the shipped update route is that affordance."""

    async def fake_find(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(task_creation, "find_similar_tasks", fake_find)
    _freeze_creation_clock(monkeypatch)
    completed = Task(
        user_id=sample_user.id,
        title="Finalise maid",
        status="done",
        completed_at=to_naive_utc(_FROZEN_LOCAL_NOW - timedelta(days=3)),
    )
    db.add(completed)
    await db.flush()
    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}

    created = await client.post("/api/tasks", headers=headers, json={"title": "Finalise maid"})
    assert created.status_code == 200, created.text

    reopened = await client.patch(
        f"/api/tasks/{completed.id}", headers=headers, json={"status": "confirmed"}
    )

    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "confirmed"
    assert reopened.json()["completed_at"] is None


def test_the_completed_match_note_copy():
    assert (
        task_creation.completed_match_note(0) == "Completed today — repeat it or create a new task?"
    )
    assert (
        task_creation.completed_match_note(1)
        == "Completed 1 day ago — repeat it or create a new task?"
    )
    assert task_creation.completed_match_note(14) == (
        "Completed 14 days ago — repeat it or create a new task?"
    )


async def test_the_similarity_judge_client_is_resolved_from_the_cheap_tier(
    db, sample_user, monkeypatch
):
    """The service, not ``find_similar_tasks``, owns the model tier (ADR-0039 amendment)."""
    from app.ai.schemas import SimilarTaskJudgement
    from app.config import settings

    seen: dict = {}

    class _Judge:
        async def complete(self, *args, **kwargs):
            return SimilarTaskJudgement()

    def fake_client(model=None):
        seen["model"] = model
        return _Judge()

    monkeypatch.setattr(task_creation, "get_llm_client", fake_client)
    db.add(Task(user_id=sample_user.id, title="Finalise maid", status="confirmed"))
    await db.flush()

    created = await task_creation.create_task_request(
        db, sample_user.id, payload={"title": "Finalise maid"}
    )

    assert seen["model"] == settings.task_similarity_model
    assert created.created is True


# --- A repeating task whose first day is ahead is still "already have" ------
# 2026-11-03 incident: "remind me to pay for car cleaning on the 1st" created a
# series with no row until Dec 1; nothing found it, so the Assistant (×4) and
# Quick Add (×1) each created another, and Dec 1 showed five identical cards.


class _OutageJudge:
    """The judge is down, so only the real candidates + exact-title fallback decide."""

    async def complete(self, *args, **kwargs):
        raise RuntimeError("model down")


def _no_judge(monkeypatch) -> None:
    monkeypatch.setattr(task_creation, "get_llm_client", lambda model=None: _OutageJudge())


async def _series_count(db) -> int:
    return await db.scalar(select(func.count()).select_from(TaskSeries))


async def _future_weekday(db, user_id: str) -> int:
    return (await user_today(db, user_id) + timedelta(days=3)).weekday()


async def test_capability_will_not_repeat_a_future_start_series(db, sample_user, monkeypatch):
    _no_judge(monkeypatch)
    capability = build_default_registry().get("tasks.create")
    params = CreateTaskInput(
        title="Pay for car cleaning",
        repeat={"freq": "weekly", "weekdays": [await _future_weekday(db, sample_user.id)]},
    )

    first = await capability.run(_context(db, sample_user.id), params)
    second = await capability.run(_context(db, sample_user.id), params)

    assert first.output["series_id"]
    assert second.output["needs_clarification"] is True
    [match] = second.output["similar_tasks"]
    assert match["series_id"] == first.output["series_id"]
    assert match["reference_number"] is None
    assert "Pay for car cleaning (repeating, next on " in second.output["question"]
    assert await _series_count(db) == 1
    assert await _task_count(db) == 0


async def test_create_route_409s_on_a_future_start_series(client, auth_headers, db, monkeypatch):
    _no_judge(monkeypatch)
    me = (await client.get("/api/auth/me", headers=auth_headers)).json()
    body = {
        "title": "Pay for car cleaning",
        "repeat": {"freq": "weekly", "weekdays": [await _future_weekday(db, me["id"])]},
    }

    first = await client.post("/api/tasks", headers=auth_headers, json=body)
    second = await client.post("/api/tasks", headers=auth_headers, json=body)

    assert first.status_code == 200, first.text
    assert second.status_code == 409, second.text
    [match] = second.json()["detail"]["tasks"]
    assert match["series_id"] == first.json()["series_id"]
    assert match["reference_number"] is None
    assert await _series_count(db) == 1
