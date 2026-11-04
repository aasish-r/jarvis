"""The one task-creation service: one duplicate question, one write, one undo.

The entry-point wiring (every route/capability/materializer calling this service)
is pinned in ``tests/test_one_task_creation_path.py``; the semantic judge itself
is tested in ``tests/ai/test_task_similarity.py``. Here the service's contract is
pinned directly, with the judge stubbed at the service seam.
"""

import pytest
from sqlalchemy import func, select

import app.domains.tasks.creation as creation
from app.ai.task_similarity import SimilarTaskSummary
from app.domains.tasks.creation import TaskCreation, TaskCreationSource, creation_undo
from app.domains.tasks.models import Task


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


# --- The duplicate question -------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [TaskCreationSource.user, TaskCreationSource.extraction],
)
async def test_a_match_writes_nothing_and_returns_the_match(db, sample_user, monkeypatch, source):
    """Both user-typed and extracted creates ask the same question."""

    async def fake_find(*args, **kwargs):
        return _match()

    monkeypatch.setattr(creation, "find_similar_tasks", fake_find)

    result = await creation.create_task_request(
        db, sample_user.id, payload={"title": "Finalise maid"}, source=source
    )

    assert result.created is False
    assert result.detail is None
    assert [task.title for task in result.duplicates] == ["Finalise maid"]
    assert await _task_count(db) == 0


async def test_the_judge_sees_the_same_candidates_for_every_asking_source(
    db, sample_user, monkeypatch
):
    """No path rewrites the query: the same title/description reach the judge."""
    seen: list[dict] = []

    async def fake_find(*args, **kwargs):
        seen.append({"title": kwargs.get("title"), "description": kwargs.get("description")})
        return []

    monkeypatch.setattr(creation, "find_similar_tasks", fake_find)
    for source in (TaskCreationSource.user, TaskCreationSource.extraction):
        await creation.create_task_request(
            db,
            sample_user.id,
            payload={"title": "Finalise maid", "description": "the maid work"},
            source=source,
        )

    assert seen == [
        {"title": "Finalise maid", "description": "the maid work"},
        {"title": "Finalise maid", "description": "the maid work"},
    ]


async def test_an_approval_does_not_ask_again(db, sample_user, monkeypatch):
    """ADR-0039: approving a staged suggestion is the user's yes."""

    async def raising_find(*args, **kwargs):
        raise AssertionError("an approved create must not re-ask")

    monkeypatch.setattr(creation, "find_similar_tasks", raising_find)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Finalise maid"},
        source=TaskCreationSource.approval,
    )

    assert result.created is True
    assert result.detail["title"] == "Finalise maid"
    assert await _task_count(db) == 1


async def test_confirm_similar_does_not_ask_again(db, sample_user, monkeypatch):
    """The REST/capability "create anyway" retry is the user's yes."""

    async def raising_find(*args, **kwargs):
        raise AssertionError("a confirmed create must not re-ask")

    monkeypatch.setattr(creation, "find_similar_tasks", raising_find)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Finalise maid"},
        confirm_similar=True,
    )

    assert result.created is True
    assert await _task_count(db) == 1


async def test_no_title_never_calls_the_judge(db, sample_user, monkeypatch):
    """A malformed payload fails at the dispatch, not inside the duplicate check."""

    async def raising_find(*args, **kwargs):
        raise AssertionError("a titleless payload has nothing to compare")

    monkeypatch.setattr(creation, "find_similar_tasks", raising_find)

    with pytest.raises(ValueError, match="title required"):
        await creation.create_task_request(db, sample_user.id, payload={})


# --- The one write and the one undo ----------------------------------------


async def test_a_create_writes_through_the_shared_dispatch(db, sample_user, monkeypatch):
    async def no_duplicates(*args, **kwargs):
        return []

    monkeypatch.setattr(creation, "find_similar_tasks", no_duplicates)

    result = await creation.create_task_request(
        db, sample_user.id, payload={"title": "Buy paint", "priority": 2}
    )

    assert result.created is True
    task = await db.get(Task, result.detail["task_id"])
    assert task.user_id == sample_user.id
    assert task.title == "Buy paint"
    assert task.status == "confirmed"  # the shared dispatcher's default


@pytest.mark.parametrize(
    ("detail", "capability", "params"),
    [
        (
            {"task_id": "t1", "title": "Buy paint"},
            "tasks.delete",
            {"task_id": "t1"},
        ),
        (
            {"task_id": "t1", "title": "Work out", "series_id": "s1"},
            "tasks.discard_series",
            {"series_id": "s1", "occurrence_ids": ["t1"]},
        ),
        (
            {"series_id": "s1", "repeat": {}, "first_occurrence_date": "2030-01-01"},
            "tasks.discard_series",
            {"series_id": "s1", "occurrence_ids": []},
        ),
        (
            {"series_id": "s1", "repeat": {}, "period_start": "2026-10-26"},
            "tasks.discard_series",
            {"series_id": "s1", "occurrence_ids": []},
        ),
    ],
)
def test_one_undo_mapping_per_create_shape(detail, capability, params):
    assert creation_undo(detail) == creation.TaskCreationUndo(capability, params)


async def test_a_one_off_create_derives_its_delete_undo(db, sample_user, monkeypatch):
    async def no_duplicates(*args, **kwargs):
        return []

    monkeypatch.setattr(creation, "find_similar_tasks", no_duplicates)

    result = await creation.create_task_request(db, sample_user.id, payload={"title": "Buy paint"})

    undo = result.undo()
    assert undo is not None
    assert undo.capability == "tasks.delete"
    assert undo.params == {"task_id": result.detail["task_id"]}


def test_nothing_created_has_no_undo():
    assert TaskCreation().undo() is None


# --- A completion the board already records is not recorded twice ----------
#
# "Completed today" is not the intentional repeat ADR-0039 amended for: it is
# the same win the user already crossed off. An extracted completion (an item
# carrying ``status: done``) therefore writes nothing when the judge returns a
# task completed earlier the same user-local day. A user-typed create keeps the
# shipped create-with-context behaviour, and a completion from an earlier day
# stays a genuine repeat.

import datetime as _dt  # noqa: E402


def _completed_match(*, days_ago: int = 0) -> SimilarTaskSummary:
    return SimilarTaskSummary(
        id="completed-task",
        reference_number=1116,
        title="Order fish food dispenser",
        status="done",
        completed_at=_dt.datetime.now(_dt.UTC).replace(tzinfo=None) - _dt.timedelta(days=days_ago),
    )


async def test_an_extracted_completion_matching_todays_completion_writes_nothing(
    db, sample_user, monkeypatch
):
    async def today_match(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(creation, "find_similar_tasks", today_match)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Order fish food dispenser", "status": "done"},
        source=TaskCreationSource.extraction,
    )

    assert result.created is False
    assert result.detail is None
    assert result.duplicates == ()
    assert result.already_recorded is True
    assert result.completed_match is not None
    assert await _task_count(db) == 0


async def test_a_user_typed_done_create_keeps_the_completed_match_context(
    db, sample_user, monkeypatch
):
    """ADR-0039's create-with-context is unchanged for a create the user asked for."""

    async def today_match(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(creation, "find_similar_tasks", today_match)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Order fish food dispenser", "status": "done"},
        source=TaskCreationSource.user,
    )

    assert result.created is True
    assert result.already_recorded is False
    assert result.completed_match is not None
    assert await _task_count(db) == 1


async def test_an_extracted_completion_matching_an_earlier_day_still_creates(
    db, sample_user, monkeypatch
):
    """A completion from an earlier local day is a genuine repeat, so it creates."""

    async def yesterday_match(*args, **kwargs):
        return [_completed_match(days_ago=1)]

    monkeypatch.setattr(creation, "find_similar_tasks", yesterday_match)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Order fish food dispenser", "status": "done"},
        source=TaskCreationSource.extraction,
    )

    assert result.created is True
    assert result.already_recorded is False
    assert await _task_count(db) == 1


async def test_an_extracted_pending_item_matching_todays_completion_still_creates(
    db, sample_user, monkeypatch
):
    """Only a *completion* is deduped: a new intention is still a new task."""

    async def today_match(*args, **kwargs):
        return [_completed_match()]

    monkeypatch.setattr(creation, "find_similar_tasks", today_match)

    result = await creation.create_task_request(
        db,
        sample_user.id,
        payload={"title": "Order fish food dispenser"},
        source=TaskCreationSource.extraction,
    )

    assert result.created is True
    assert result.already_recorded is False
    assert await _task_count(db) == 1
