"""One task-creation path: every entry point calls the one service.

Two guarantees are pinned here, the phase-A half of #311's test deliverable:

1. **One creation path.** A spy on
   :func:`app.domains.tasks.creation.create_task_request` records a call for every
   entry point that can manufacture a task: the REST create route, the Assistant's
   ``tasks.create`` capability, the Android device quick-add route, Journal
   extraction and fitness capture. None of them writes a task by another route.
2. **Duplicate-policy parity.** With the semantic judge stubbed to return the
   same match, every path sends the *same title and description* to the judge and
   makes the *same decision*: an **open** same-intent task writes nothing and
   surfaces the match in its own envelope (a REST/device ``409``, the
   Capability's ``needs_clarification``, a staged bell suggestion carrying
   ``parsed_data.similar_task``), while a task **completed in the last 30 days**
   is context only — every path creates the new task, and the surfaces that can
   carry it report the completed match (ADR-0039 amendment, #313). A create the
   user has explicitly confirmed (``confirm_similar`` or approving the staged
   suggestion) goes through without asking again (ADR-0039).
"""

from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import bcrypt
import pytest
from sqlalchemy import func, select

import app.domains.tasks.creation as creation
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import CreateTaskInput
from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.ai.task_similarity import SimilarTaskSummary
from app.core.auth.service import create_token
from app.core.time import to_naive_utc
from app.core.time import today as user_today
from app.domains.journal.dedupe import DedupeDecision
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task
from app.domains.wellbeing.models import WellbeingDevice

_SECRET = "secret"  # pragma: allowlist secret

#: A fixed user-local afternoon, so "completed N days ago" copy is exact.
_FROZEN_LOCAL_NOW = datetime(2026, 10, 28, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


def _match() -> list[SimilarTaskSummary]:
    return [
        SimilarTaskSummary(
            id="existing-task",
            reference_number=1116,
            title="Finalise maid",
            status="confirmed",
        )
    ]


def _completed_match(days_ago: int = 3) -> SimilarTaskSummary:
    return SimilarTaskSummary(
        id="completed-task",
        reference_number=1116,
        title="Finalise maid",
        status="done",
        completed_at=to_naive_utc(_FROZEN_LOCAL_NOW - timedelta(days=days_ago)),
    )


def _freeze_creation_clock(monkeypatch) -> None:
    async def frozen_now(_db, _user_id):
        return _FROZEN_LOCAL_NOW

    monkeypatch.setattr(creation, "user_now", frozen_now)


async def _task_count(db) -> int:
    return await db.scalar(select(func.count()).select_from(Task))


def _auth(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _task_item(title: str, *, confidence: float = 0.95) -> FullExtractionResult:
    return FullExtractionResult(
        items=[
            ExtractedItem(
                type="task",
                body_text=title,
                parsed_data={"title": title, "priority": 3},
                confidence=confidence,
            )
        ]
    )


@contextmanager
def _extraction(result: FullExtractionResult):
    """Patch the typed extraction pipeline and the deterministic dedupe.

    The Journal and fitness-capture paths both call the one pipeline function;
    the dedupe is deterministic (no second judge), so the decision is supplied
    directly when a test needs no matches.
    """
    with (
        patch("app.domains.journal.service.extract_items", AsyncMock(return_value=result)),
        patch("app.domains.fitness.capture.extract_items", AsyncMock(return_value=result)),
        patch(
            "app.domains.journal.service.dedupe_extracted_items",
            Mock(return_value=[DedupeDecision(new_index=i) for i in range(len(result.items))]),
        ),
    ):
        yield


@pytest.fixture
def creation_spy(monkeypatch) -> list[dict]:
    """Instrument the service: every create request is recorded, then forwarded."""
    calls: list[dict] = []
    real = creation.create_task_request

    async def spy(*args, **kwargs):
        calls.append(
            {
                "source": kwargs.get("source"),
                "title": (kwargs.get("payload") or {}).get("title"),
            }
        )
        return await real(*args, **kwargs)

    monkeypatch.setattr(creation, "create_task_request", spy)
    return calls


@pytest.fixture
def no_duplicates(monkeypatch) -> None:
    async def fake_find(*args, **kwargs):
        return []

    monkeypatch.setattr(creation, "find_similar_tasks", fake_find)


async def _device_for(db, user_id: str) -> WellbeingDevice:
    device = WellbeingDevice(
        user_id=user_id,
        name="Phone",
        token_hash=bcrypt.hashpw(_SECRET.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    return device


# --- The five entry points --------------------------------------------------


async def test_every_entry_point_creates_through_the_one_service(
    client, db, sample_user, creation_spy, no_duplicates
):
    headers = _auth(sample_user.id)
    registry = build_default_registry()
    capability = registry.get("tasks.create")
    today = await user_today(db, sample_user.id)

    # 1. REST create route (Tasks UI).
    res = await client.post("/api/tasks", headers=headers, json={"title": "REST task"})
    assert res.status_code == 200, res.text

    # 2. Assistant capability.
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today),
        CreateTaskInput(title="Capability task"),
    )
    assert result.output["task_id"]

    # 3. Android device quick-add.
    device = await _device_for(db, sample_user.id)
    res = await client.post(
        "/api/planner/device/tasks",
        headers={"Authorization": f"Bearer {device.id}.{_SECRET}"},
        json={"title": "Device task"},
    )
    assert res.status_code == 201, res.text

    # 4. Journal extraction (live path).
    saved = await client.put(
        f"/api/journal/{today}", headers=headers, json={"text": "Need to journal task."}
    )
    assert saved.status_code == 200, saved.text
    with _extraction(_task_item("Journal task")):
        res = await client.post(f"/api/journal/{today}/extract", headers=headers)
    assert res.status_code == 200, res.text

    # 5. Fitness capture.
    with _extraction(_task_item("Fitness task")):
        res = await client.post(
            "/api/fitness/capture",
            headers=headers,
            json={"text": "I should fitness task.", "source_type": "fitness_page"},
        )
    assert res.status_code == 200, res.text

    assert [call["source"] for call in creation_spy] == [
        creation.TaskCreationSource.user,
        creation.TaskCreationSource.user,
        creation.TaskCreationSource.user,
        creation.TaskCreationSource.extraction,
        creation.TaskCreationSource.extraction,
    ]
    assert [call["title"] for call in creation_spy] == [
        "REST task",
        "Capability task",
        "Device task",
        "Journal task",
        "Fitness task",
    ]
    assert await _task_count(db) == 5


async def test_the_same_duplicate_decision_on_every_path(client, db, sample_user, monkeypatch):
    """Same candidates, same decision: no path writes a second same-intent task."""
    seen: list[tuple[str, str | None]] = []

    async def fake_find(*args, **kwargs):
        seen.append((kwargs.get("title"), kwargs.get("description")))
        return _match()

    monkeypatch.setattr(creation, "find_similar_tasks", fake_find)
    headers = _auth(sample_user.id)
    registry = build_default_registry()
    capability = registry.get("tasks.create")
    today = await user_today(db, sample_user.id)

    # 1. REST create route -> 409 with the matches.
    res = await client.post("/api/tasks", headers=headers, json={"title": "Finalise maid"})
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["code"] == "similar_tasks"

    # 2. Assistant capability -> clarification, nothing saved.
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today),
        CreateTaskInput(title="Finalise maid"),
    )
    assert result.output["needs_clarification"] is True
    assert result.output["similar_tasks"][0]["title"] == "Finalise maid"

    # 3. Android device quick-add -> the same 409 envelope as REST.
    device = await _device_for(db, sample_user.id)
    res = await client.post(
        "/api/planner/device/tasks",
        headers={"Authorization": f"Bearer {device.id}.{_SECRET}"},
        json={"title": "Finalise maid"},
    )
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["code"] == "similar_tasks"

    # 4. Journal extraction -> staged for review, never created.
    saved = await client.put(
        f"/api/journal/{today}", headers=headers, json={"text": "Maid still needs finalising."}
    )
    assert saved.status_code == 200, saved.text
    with _extraction(_task_item("Finalise maid")):
        res = await client.post(f"/api/journal/{today}/extract", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1

    # 5. Fitness capture -> staged for review, never created.
    with _extraction(_task_item("Finalise maid")):
        res = await client.post(
            "/api/fitness/capture",
            headers=headers,
            json={"text": "Finalise the maid.", "source_type": "fitness_page"},
        )
    assert res.status_code == 200, res.text

    # Same question: every asking path sent the identical title (and no
    # description, which none of the gestures carried).
    assert seen == [("Finalise maid", None)] * 5
    # Same decision: nothing was written; the bell holds the review rows.
    assert await _task_count(db) == 0
    suggestions = (await db.scalars(select(Suggestion))).all()
    assert sorted(s.type for s in suggestions) == ["task", "task"]
    assert [s.parsed_data["similar_task"]["reference_number"] for s in suggestions] == [1116, 1116]


async def test_the_same_completed_match_decision_on_every_path(
    client, db, sample_user, creation_spy, monkeypatch
):
    """A completed match is context: no path is gated, by the same service policy.

    This is the open-vs-completed half of the parity guarantee (#313): with the
    judge returning a task the user *completed* three days ago, all five entry
    points create the new task (instead of a 409/clarification/staged row), and
    the surfaces that have room for it report the completed match as context.
    """
    completed = _completed_match()
    seen: list[tuple[str, str | None]] = []

    async def fake_find(*args, **kwargs):
        seen.append((kwargs.get("title"), kwargs.get("description")))
        return [completed]

    monkeypatch.setattr(creation, "find_similar_tasks", fake_find)
    _freeze_creation_clock(monkeypatch)
    headers = _auth(sample_user.id)
    registry = build_default_registry()
    capability = registry.get("tasks.create")
    today = await user_today(db, sample_user.id)

    # 1. REST create route -> 200 (no 409), with the completed match as context.
    res = await client.post("/api/tasks", headers=headers, json={"title": "Finalise maid"})
    assert res.status_code == 200, res.text
    assert res.json()["completed_match"]["id"] == completed.id
    assert res.json()["completed_match_note"] == (
        "Completed 3 days ago — repeat it or create a new task?"
    )

    # 2. Assistant capability -> created, no clarification, same context.
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today),
        CreateTaskInput(title="Finalise maid"),
    )
    assert result.output["task_id"]
    assert result.output["needs_clarification"] is False
    assert result.output["completed_match"]["id"] == completed.id
    assert result.output["completed_match_note"] == (
        "Completed 3 days ago — repeat it or create a new task?"
    )

    # 3. Android device quick-add -> 201 with the same additive context.
    device = await _device_for(db, sample_user.id)
    res = await client.post(
        "/api/planner/device/tasks",
        headers={"Authorization": f"Bearer {device.id}.{_SECRET}"},
        json={"title": "Finalise maid"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["completed_match"]["id"] == completed.id

    # 4. Journal extraction -> materialized, not staged in the bell.
    saved = await client.put(
        f"/api/journal/{today}", headers=headers, json={"text": "Maid still needs finalising."}
    )
    assert saved.status_code == 200, saved.text
    with _extraction(_task_item("Finalise maid")):
        res = await client.post(f"/api/journal/{today}/extract", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 0

    # 5. Fitness capture -> materialized, not staged in the bell.
    with _extraction(_task_item("Finalise maid")):
        res = await client.post(
            "/api/fitness/capture",
            headers=headers,
            json={"text": "Finalise the maid.", "source_type": "fitness_page"},
        )
    assert res.status_code == 200, res.text
    assert res.json()["suggestions"] == []
    assert [entry["table"] for entry in res.json()["saved"]] == ["tasks"]

    # Same question on every path, same decision: create. Nothing staged.
    assert seen == [("Finalise maid", None)] * 5
    assert await _task_count(db) == 5
    assert (await db.scalars(select(Suggestion))).all() == []


async def test_a_confirmed_create_on_any_path_does_not_ask_again(
    client, db, sample_user, monkeypatch
):
    """The user's yes is honoured everywhere: the retry and the approval."""

    async def raising_find(*args, **kwargs):
        raise AssertionError("a confirmed create must not re-ask")

    monkeypatch.setattr(creation, "find_similar_tasks", raising_find)
    headers = _auth(sample_user.id)

    # REST retry ("Create anyway").
    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Finalise maid", "confirm_similar": True},
    )
    assert res.status_code == 200, res.text

    # Approving a staged suggestion (the bell's approve gesture).
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Finalise maid",
        parsed_data={"title": "Finalise maid", "priority": 3},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()
    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)
    assert res.status_code == 200, res.text

    assert await _task_count(db) == 2
