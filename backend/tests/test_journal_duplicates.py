"""Semantic duplicate detection for journal extraction.

Covers the judge itself (the intra-batch gate and the ``duplicate_of_new_index``
validation) and the journal reconcile behaviour around it:

* a repeated intent inside one engine response is materialized once, and the
  later item is counted as ``skipped_duplicate``;
* a task the user already has — active or finished in the last 30 days — is not
  silently re-created and not silently dropped: the extraction stages a pending
  ``task`` suggestion carrying ``parsed_data.similar_task``;
* a task this entry itself already materialized still skips without staging.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


class _FakeSuggestion:
    """Light stand-in for a Suggestion ORM instance."""

    def __init__(self, id: str, type: str, status: str, body_text: str):
        self.id = id
        self.type = type
        self.status = status
        self.body_text = body_text
        self.parsed_data: dict = {}


def _task_item(body_text: str, *, confidence: float = 0.69) -> ExtractedItem:
    return ExtractedItem(
        type="task",
        body_text=body_text,
        parsed_data={"title": body_text, "priority": 3},
        confidence=confidence,
    )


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


def _run_extraction(items: list[ExtractedItem], decisions: list[JudgeDecision]):
    """Patch the engine and the judge, returning (engine_patch, judge_patch, judge_mock)."""
    judge_mock = AsyncMock(return_value=decisions)
    return (
        patch(
            "app.domains.journal.service.extract_items",
            AsyncMock(return_value=FullExtractionResult(items=items)),
        ),
        patch("app.ai.suggestion_judge.SuggestionJudge.judge", judge_mock),
        judge_mock,
    )


# ---- The judge: intra-batch gate + duplicate_of_new_index validation --------


async def test_judge_runs_for_a_multi_item_batch_without_any_context():
    """One engine response can repeat an intent; the judge must compare items."""
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    response = json.dumps(
        {
            "decisions": [
                {"new_index": 0},
                {"new_index": 1, "duplicate_of_new_index": 0},
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)) as llm:
        decisions = await judge.judge(
            existing=[],
            new_items=[_task_item("Finalise maid"), _task_item("Finish the maid work")],
        )

    assert llm.call_count == 1
    assert [d.new_index for d in decisions] == [0, 1]
    assert decisions[0].duplicate_of_new_index is None
    assert decisions[1].duplicate_of_new_index == 0


async def test_judge_still_skips_a_lone_item_without_context():
    """A single item has nothing to compare against; no LLM call is made."""
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    with patch("app.ai.llm.acompletion") as llm:
        decisions = await judge.judge(existing=[], new_items=[_task_item("Call amma")])

    assert llm.call_count == 0
    assert decisions == []


@pytest.mark.parametrize(
    ("target_index", "duplicate_index"),
    [
        (0, 1),  # points at a LATER item
        (1, 1),  # points at itself
        (1, 5),  # out of range
        (1, -1),  # negative
    ],
)
async def test_judge_ignores_a_duplicate_index_that_is_not_earlier(
    target_index: int, duplicate_index: int
):
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    payload = [{"new_index": 0}, {"new_index": 1}]
    payload[target_index]["duplicate_of_new_index"] = duplicate_index
    response = json.dumps({"decisions": payload})
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[], new_items=[_task_item("Call amma"), _task_item("Phone amma")]
        )

    by_index = {d.new_index: d for d in decisions}
    assert by_index[target_index].duplicate_of_new_index is None


async def test_judge_keeps_only_the_highest_priority_match_signal():
    """match_id wins over matched_record, which wins over duplicate_of_new_index."""
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    response = json.dumps(
        {
            "decisions": [
                {
                    "new_index": 0,
                    "match_id": "s1",
                    "matched_record": {"kind": "learning", "id": "l1"},
                },
                {
                    "new_index": 1,
                    "matched_record": {"kind": "learning", "id": "l1"},
                    "duplicate_of_new_index": 0,
                },
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[_FakeSuggestion("s1", "task", "pending", "Call amma")],
            new_items=[_task_item("Call amma"), _task_item("Phone amma")],
            records=[{"kind": "learning", "id": "l1", "summary": "Small batches"}],
        )

    by_index = {d.new_index: d for d in decisions}
    assert by_index[0].match_id == "s1"
    assert by_index[0].matched_record is None
    assert by_index[0].duplicate_of_new_index is None
    assert by_index[1].match_id is None
    assert by_index[1].matched_record == {"kind": "learning", "id": "l1"}
    assert by_index[1].duplicate_of_new_index is None


async def test_judge_rejects_a_duplicate_index_of_another_type():
    """An intra-batch duplicate must point at an earlier item of the SAME type."""
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    response = json.dumps(
        {
            "decisions": [
                {"new_index": 0},
                {"new_index": 1, "duplicate_of_new_index": 0},
            ]
        }
    )
    new_items = [
        _task_item("Call amma"),
        ExtractedItem(
            type="workout",
            body_text="Ran 5k",
            parsed_data={"activity": "running"},
            confidence=0.9,
        ),
    ]
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=[], new_items=new_items)

    by_index = {d.new_index: d for d in decisions}
    assert by_index[1].duplicate_of_new_index is None


async def test_judge_rejects_a_task_matched_record_for_a_non_task_item():
    """A cross-type task match is a hallucination; it must not stage a task."""
    from app.ai.suggestion_judge import SuggestionJudge

    judge = SuggestionJudge(LiteLLMClient(model="test-model"))
    response = json.dumps(
        {
            "decisions": [
                {"new_index": 0, "matched_record": {"kind": "task", "id": "t1"}},
            ]
        }
    )
    workout = ExtractedItem(
        type="workout",
        body_text="Ran 5k",
        parsed_data={"activity": "running"},
        confidence=0.9,
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[],
            new_items=[workout],
            active_tasks=[{"id": "t1", "title": "Run 5k", "status": "confirmed"}],
        )

    assert len(decisions) == 1
    assert decisions[0].matched_record is None
    assert decisions[0].match_id is None


# ---- Journal reconcile: intra-batch dedupe ---------------------------------


async def test_intra_batch_semantic_duplicate_creates_one_row(client, auth_headers, db):
    """Two wordings of one intent in one run yield a single suggestion."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    await _save_entry(client, auth_headers, "2026-08-01", "Need to finalise the maid work.")
    engine_patch, judge_patch, judge_mock = _run_extraction(
        [_task_item("Finalise maid"), _task_item("Finish the maid work")],
        [JudgeDecision(new_index=0), JudgeDecision(new_index=1, duplicate_of_new_index=0)],
    )
    with engine_patch, judge_patch:
        res = await client.post("/api/journal/2026-08-01/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert judge_mock.await_count == 1  # gate: multi-item batch, nothing pre-existing
    assert res.json()["suggestion_count"] == 1

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert [s.type for s in suggestions] == ["task"]
    assert [s.body_text for s in suggestions] == ["Finalise maid"]
    assert suggestions[0].status == "pending"
    assert (await db.scalars(select(Task))).all() == []


# ---- Journal reconcile: cross-day duplicates are staged --------------------


async def test_cross_day_completed_task_is_staged_for_review(client, auth_headers, db):
    """A finished task re-mentioned within 30 days becomes a pending duplicate."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    task_ref = created.json()["reference_number"]
    completed = await client.post(f"/api/tasks/{task_id}/complete", headers=auth_headers)
    assert completed.status_code == 200, completed.text

    await _save_entry(client, auth_headers, "2026-08-02", "Maid still needs finalising.")
    engine_patch, judge_patch, judge_mock = _run_extraction(
        [_task_item("Finish the maid work")],
        [JudgeDecision(new_index=0, matched_record={"kind": "task", "id": task_id})],
    )
    with engine_patch, judge_patch:
        res = await client.post("/api/journal/2026-08-02/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1

    # The judge saw the recently completed task: the cross-day list is not
    # active-only any more.
    context = judge_mock.call_args.kwargs["active_tasks"]
    assert [t["id"] for t in context] == [task_id]
    assert context[0]["status"] == "done"

    tasks = (await db.scalars(select(Task))).all()
    assert [task.id for task in tasks] == [task_id]  # no second row

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert len(suggestions) == 1
    staged = suggestions[0]
    assert staged.status == "pending"
    assert staged.type == "task"
    assert staged.body_text == "Finish the maid work"
    assert staged.parsed_data["title"] == "Finish the maid work"
    assert staged.parsed_data["similar_task"] == {
        "id": task_id,
        "reference_number": task_ref,
        "title": "Finalise maid",
        "status": "done",
    }


async def test_cross_day_active_task_is_staged_for_review(client, auth_headers, db):
    """An active task re-mentioned on a later day becomes a pending duplicate."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    task_ref = created.json()["reference_number"]

    await _save_entry(client, auth_headers, "2026-08-03", "Still need to finalise the maid.")
    engine_patch, judge_patch, judge_mock = _run_extraction(
        [_task_item("Finalise the maid work")],
        [JudgeDecision(new_index=0, matched_record={"kind": "task", "id": task_id})],
    )
    with engine_patch, judge_patch:
        res = await client.post("/api/journal/2026-08-03/extract", headers=auth_headers)

    assert res.status_code == 200, res.text
    assert judge_mock.call_args.kwargs["active_tasks"][0]["id"] == task_id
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
    """Re-extraction with the same match must not stage a second pending duplicate."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Finalise maid"})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]

    await _save_entry(client, auth_headers, "2026-08-05", "Maid still needs finalising.")
    engine_patch, judge_patch, _judge_mock = _run_extraction(
        [_task_item("Finish the maid work")],
        [JudgeDecision(new_index=0, matched_record={"kind": "task", "id": task_id})],
    )
    with engine_patch, judge_patch:
        first = await client.post("/api/journal/2026-08-05/extract", headers=auth_headers)
        # A second (rebuild) run with the same judge answer must be a no-op.
        second = await client.post("/api/journal/2026-08-05/extract", headers=auth_headers)

    assert first.status_code == 200, first.text
    assert first.json()["suggestion_count"] == 1
    assert second.status_code == 200, second.text
    assert second.json()["suggestion_count"] == 0

    suggestions = (await db.scalars(select(Suggestion))).all()
    assert len(suggestions) == 1
    assert suggestions[0].status == "pending"
    assert suggestions[0].parsed_data["similar_task"]["id"] == task_id


async def test_own_materialized_task_still_skips_without_staging(client, auth_headers, db):
    """A row this entry itself created is a re-extraction, not a cross-day dupe."""
    from sqlalchemy import select

    from app.core.models import User
    from app.domains.journal.service import get_entry, trigger_extraction
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    await _save_entry(client, auth_headers, "2026-08-04", "Need to finalise the maid.")
    item = _task_item("Finalise maid", confidence=0.90)  # auto-materializes a task

    with patch(
        "app.domains.journal.service.extract_items",
        AsyncMock(return_value=FullExtractionResult(items=[item])),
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

    engine_patch, judge_patch, _judge_mock = _run_extraction(
        [item],
        [JudgeDecision(new_index=0, matched_record={"kind": "task", "id": own_task_id})],
    )
    with engine_patch, judge_patch:
        count = await trigger_extraction(db, user_id, entry)
        await db.commit()

    # This entry's own row: keep the current skip, no review item is staged.
    assert count == 0
    assert (await db.scalars(select(Suggestion))).all() == []
    tasks = (await db.scalars(select(Task))).all()
    assert [(task.id, task.title) for task in tasks] == [(own_task_id, "Finalise maid")]
