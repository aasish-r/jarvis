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

from datetime import UTC, date, datetime, timedelta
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


def _task_item(
    body_text: str, *, confidence: float = 0.69, status: str | None = None
) -> ExtractedItem:
    parsed_data: dict = {"title": body_text, "priority": 3}
    if status is not None:
        parsed_data["status"] = status
    return ExtractedItem(
        type="task",
        body_text=body_text,
        parsed_data=parsed_data,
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


async def test_cross_day_completed_task_creates_a_new_task(client, auth_headers, db):
    """A finished one-off re-mentioned is created: completed matches are context (ADR-0039)."""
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
    # the one service; the completed match does not gate or stage the create.
    with (
        _extraction(_task_item("Finish the maid work", confidence=0.95)),
        patch(
            "app.domains.tasks.creation.find_similar_tasks",
            AsyncMock(return_value=_match(task_id, task_ref, status="done")),
        ),
    ):
        res = await client.post("/api/journal/2026-08-02/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 0

    tasks = (await db.scalars(select(Task))).all()
    # The completed task plus the intentionally repeated new one; no review row.
    assert len(tasks) == 2
    assert (await db.scalars(select(Suggestion))).all() == []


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


# ---- A completion the board already records is not recorded twice ----------
#
# The incident this pins (production, 2026-11-04): the user crossed "Order fish
# food dispenser" off the board at 15:59 local, then wrote the journal entry that
# mentions ordering it and ran "Extract insights". The extraction item carries
# ``status: done``; the semantic judge returned the task the user had completed a
# minute earlier as a match, and the completed-match rule (ADR-0039) created a
# *second* done task for the same win. The board then showed the same task twice.
# A completion the user already recorded is not an intentional repeat: nothing may
# be written, on either the delta path or the manual rebuild.


async def _completed_task(client, auth_headers, db, title: str) -> SimilarTaskSummary:
    """Create and complete one task, returning the match the judge would return."""
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": title})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    completed = await client.post(f"/api/tasks/{task_id}/complete", headers=auth_headers)
    assert completed.status_code == 200, completed.text
    row = await db.get(Task, task_id)
    await db.refresh(row)
    return SimilarTaskSummary(
        id=row.id,
        reference_number=row.reference_number,
        title=row.title,
        status="done",
        completed_at=row.completed_at,
    )


async def _done_match(match: SimilarTaskSummary):
    return patch(
        "app.domains.tasks.creation.find_similar_tasks",
        AsyncMock(return_value=[match]),
    )


async def test_delta_extraction_does_not_record_a_completion_twice(client, auth_headers, db):
    """A done item matching a task completed today writes nothing (no bell row)."""
    from app.core.models import User
    from app.domains.journal.service import get_entry, trigger_extraction
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    match = await _completed_task(client, auth_headers, db, "Order fish food dispenser")
    await _save_entry(
        client, auth_headers, "2026-08-06", "Ordering a fish food dispenser took just minutes."
    )
    user_id = await db.scalar(select(User.id).where(User.email == "dupes@example.com"))
    entry = await get_entry(db, user_id, date(2026, 8, 6))
    assert entry is not None

    with (
        _extraction(_task_item("Order fish food dispenser", confidence=0.95, status="done")),
        await _done_match(match),
    ):
        count = await trigger_extraction(db, user_id, entry)
        await db.commit()

    assert count == 0
    tasks = (await db.scalars(select(Task))).all()
    assert [(task.id, task.status) for task in tasks] == [(match.id, "done")]
    assert (await db.scalars(select(Suggestion))).all() == []


async def test_manual_rebuild_does_not_record_a_completion_twice(client, auth_headers, db):
    """The reported flow: a rebuild of an edited entry creates no duplicate done task."""
    from app.domains.tasks.models import Task

    match = await _completed_task(client, auth_headers, db, "Order fish food dispenser")
    item = _task_item("Order fish food dispenser", confidence=0.95, status="done")
    await _save_entry(
        client, auth_headers, "2026-08-07", "Ordering a fish food dispenser took just minutes."
    )

    with _extraction(item), await _done_match(match):
        first = await client.post("/api/journal/2026-08-07/extract", headers=auth_headers)
        second = await client.post("/api/journal/2026-08-07/extract", headers=auth_headers)

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    tasks = (await db.scalars(select(Task))).all()
    # The completion the user recorded is the only row; a retried rebuild is a no-op.
    assert [(task.id, task.title, task.status) for task in tasks] == [
        (match.id, "Order fish food dispenser", "done")
    ]


async def test_a_completion_from_an_earlier_day_is_still_created(client, auth_headers, db):
    """A genuine repeat stays a create: the guard is same-local-day only."""
    from app.domains.tasks.models import Task

    match = await _completed_task(client, auth_headers, db, "Order fish food dispenser")
    row = await db.get(Task, match.id)
    await db.refresh(row)
    row.completed_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1)
    await db.flush()
    yesterday_match = match.model_copy(update={"completed_at": row.completed_at})

    await _save_entry(
        client, auth_headers, "2026-08-08", "Ordered another fish food dispenser today."
    )
    with (
        _extraction(_task_item("Order fish food dispenser", confidence=0.95, status="done")),
        await _done_match(yesterday_match),
    ):
        res = await client.post("/api/journal/2026-08-08/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    tasks = (await db.scalars(select(Task))).all()
    assert sorted(task.status for task in tasks) == ["done", "done"]
    assert len({task.id for task in tasks}) == 2
