"""Duplicate behaviour for journal extraction, on the new one-policy path.

The Journal used to run a second LLM judge for every duplicate question. Phase B
of #311 deletes that judge: the one task-creation service owns the duplicate
*question* for task writes (ADR-0039/ADR-0051), and the remaining dedupe is
deterministic (``tests/domains/test_journal_dedupe.py``). These are the
end-to-end consequences, retargeted from the judge-era tests:

* two identical items in one model response materialize once;
* a task the user already has (active or finished recently) is not silently
  re-created: the extraction stages the same ``similar_task`` review envelope as
  every other create entry point, through the one creation service;
* a row this entry itself already materialized is a re-extraction, not a
  cross-day duplicate, and does not stage anything.

The semantic judge itself and policy parity are pinned where they now live:
``tests/test_task_similarity.py`` and ``tests/test_one_task_creation_path.py``.
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.ai.task_similarity import SimilarTaskSummary


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "dupes@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Dupes",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _save_entry(client, auth_headers, entry_date: str, text: str) -> None:
    res = await client.put(f"/api/journal/{entry_date}", headers=auth_headers, json={"text": text})
    assert res.status_code == 200, res.text


def _task_item(body_text: str, *, confidence: float = 0.69) -> ExtractedItem:
    return ExtractedItem(
        type="task",
        body_text=body_text,
        parsed_data={"title": body_text, "priority": 3},
        confidence=confidence,
    )


def _extraction(*items: ExtractedItem):
    return patch(
        "app.domains.journal.service.extract_items",
        AsyncMock(return_value=FullExtractionResult(items=list(items))),
    )


def _match(
    task_id: str, reference_number: int = 1116, *, status: str = "confirmed"
) -> list[SimilarTaskSummary]:
    return [
        SimilarTaskSummary(
            id=task_id,
            reference_number=reference_number,
            title="Finalise maid",
            status=status,
        )
    ]


async def _no_match(*_args, **_kwargs) -> list[SimilarTaskSummary]:
    return []


# ---- Intra-run dedupe (deterministic) --------------------------------------


async def test_verbatim_repeat_in_one_response_creates_one_row(client, auth_headers, db):
    """Two identical items in one model response yield a single suggestion."""
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    await _save_entry(client, auth_headers, "2026-08-01", "Need to finalise the maid work.")
    with _extraction(_task_item("Finalise maid"), _task_item("Finalise maid")):
        res = await client.post("/api/journal/2026-08-01/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert [s.type for s in suggestions] == ["task"]
    assert [s.body_text for s in suggestions] == ["Finalise maid"]
    assert suggestions[0].status == "pending"
    assert (await db.scalars(select(Task))).all() == []


# ---- Cross-day duplicates: the one creation-service policy -----------------


async def test_cross_day_completed_task_is_staged_for_review(client, auth_headers, db):
    """A finished task re-mentioned becomes the one duplicate review envelope."""
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    task_ref = created.json()["reference_number"]
    completed = await client.post(f"/api/tasks/{task_id}/complete", headers=auth_headers)
    assert completed.status_code == 200, completed.text

    await _save_entry(client, auth_headers, "2026-08-02", "Maid still needs finalising.")
    # A confident item goes through the materializer, which hands the create to
    # the one service; the service finds the existing task and stages review.
    with (
        _extraction(_task_item("Finish the maid work", confidence=0.95)),
        patch(
            "app.domains.tasks.creation.find_similar_tasks",
            AsyncMock(return_value=_match(task_id, task_ref, status="done")),
        ),
    ):
        res = await client.post("/api/journal/2026-08-02/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1

    tasks = (await db.scalars(select(Task))).all()
    assert [task.id for task in tasks] == [task_id]  # no second row

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert len(suggestions) == 1
    staged = suggestions[0]
    assert staged.status == "pending"
    assert staged.type == "task"
    assert staged.body_text == "Finish the maid work"
    assert staged.parsed_data["similar_task"] == {
        "id": task_id,
        "reference_number": task_ref,
        "title": "Finalise maid",
        "status": "done",
    }


async def test_cross_day_active_task_is_staged_for_review(client, auth_headers, db):
    """The same review envelope is produced for an active existing task."""
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    task_id = created.json()["id"]
    task_ref = created.json()["reference_number"]

    await _save_entry(client, auth_headers, "2026-08-03", "Still need to finalise the maid.")
    with (
        _extraction(_task_item("Finalise the maid work", confidence=0.95)),
        patch(
            "app.domains.tasks.creation.find_similar_tasks",
            AsyncMock(return_value=_match(task_id, task_ref)),
        ),
    ):
        res = await client.post("/api/journal/2026-08-03/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert [task.id for task in (await db.scalars(select(Task))).all()] == [task_id]

    staged = await db.scalar(select(Suggestion))
    assert staged is not None
    assert staged.status == "pending"
    assert staged.parsed_data["similar_task"] == {
        "id": task_id,
        "reference_number": task_ref,
        "title": "Finalise maid",
        "status": "confirmed",
    }


async def test_cross_day_duplicate_is_staged_only_once(client, auth_headers, db):
    """A re-extraction with the same item does not stage a second review row."""
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    task_id = created.json()["id"]

    await _save_entry(client, auth_headers, "2026-08-05", "Maid still needs finalising.")
    item = _task_item("Finish the maid work", confidence=0.95)
    with (
        _extraction(item),
        patch(
            "app.domains.tasks.creation.find_similar_tasks",
            AsyncMock(return_value=_match(task_id)),
        ),
    ):
        first = await client.post("/api/journal/2026-08-05/extract", headers=auth_headers)
        second = await client.post("/api/journal/2026-08-05/extract", headers=auth_headers)

    assert first.status_code == 200, first.text
    assert first.json()["suggestion_count"] == 1
    assert second.status_code == 200, second.text
    assert second.json()["suggestion_count"] == 0

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert len(suggestions) == 1
    assert suggestions[0].status == "pending"
    assert suggestions[0].parsed_data["similar_task"]["id"] == task_id
    assert [task.id for task in (await db.scalars(select(Task))).all()] == [task_id]


# ---- This entry's own row is a re-extraction, not a duplicate --------------


async def test_own_materialized_task_still_skips_without_staging(client, auth_headers, db):
    """A task this entry itself created is never staged as a cross-day duplicate."""
    from app.core.models import User
    from app.domains.journal.service import get_entry, trigger_extraction
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    await _save_entry(client, auth_headers, "2026-08-04", "Need to finalise the maid.")
    item = _task_item("Finalise maid", confidence=0.90)  # auto-materializes a task

    with (
        _extraction(item),
        patch("app.domains.tasks.creation.find_similar_tasks", new=_no_match),
    ):
        await client.post("/api/journal/2026-08-04/extract", headers=auth_headers)

    tasks = (await db.scalars(select(Task))).all()
    assert [task.title for task in tasks] == ["Finalise maid"]
    own_task_id = tasks[0].id

    await _save_entry(
        client, auth_headers, "2026-08-04", "Need to finalise the maid. Still pending."
    )
    user_id = await db.scalar(select(User.id).where(User.email == "dupes@example.com"))
    entry = await get_entry(db, user_id, date(2026, 8, 4))
    assert entry is not None

    with (
        _extraction(item),
        patch("app.domains.tasks.creation.find_similar_tasks", new=_no_match),
    ):
        count = await trigger_extraction(db, user_id, entry)
        await db.commit()

    # This entry's own row: keep the current skip, no review item is staged.
    assert count == 0
    assert (await db.scalars(select(Suggestion))).all() == []
    tasks = (await db.scalars(select(Task))).all()
    assert [(task.id, task.title) for task in tasks] == [(own_task_id, "Finalise maid")]
