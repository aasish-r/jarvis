import asyncio
import json
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


# Triage that yields no items, so a mocked extraction run needs a single call.
_NO_ITEMS_TRIAGE = json.dumps(
    {
        "has_tasks": False,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
    }
)


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_save_creates_entry(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["input_source_id"] is not None
    assert data["saved_at"] is not None


async def test_save_upserts_same_date(client, auth_headers):
    r1 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    r2 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Updated draft."},
    )
    assert r1.json()["input_source_id"] == r2.json()["input_source_id"]


async def test_get_entry(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Today was productive."},
    )
    res = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["text"] == "Today was productive."
    assert res.json()["date"] == "2026-05-01"
    assert res.json()["extraction_status"] == "pending"


async def test_get_entry_not_found(client, auth_headers):
    res = await client.get("/api/journal/2026-01-01", headers=auth_headers)
    assert res.status_code == 404


async def test_list_recent(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Day 1"},
    )
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Day 2"},
    )
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Day 3"},
    )
    res = await client.get("/api/journal/recent?days=2", headers=auth_headers)
    assert res.status_code == 200
    entries = res.json()
    assert len(entries) == 2
    assert entries[0]["date"] == "2026-05-03"
    assert entries[1]["date"] == "2026-05-02"


async def test_journal_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1 journal"})
    await client.put("/api/journal/2026-05-01", headers=h2, json={"text": "U2 journal"})

    e1 = await client.get("/api/journal/2026-05-01", headers=h1)
    e2 = await client.get("/api/journal/2026-05-01", headers=h2)
    assert e1.json()["text"] == "U1 journal"
    assert e2.json()["text"] == "U2 journal"


async def test_extract_creates_suggestions(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Went for a run. Need to call amma."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": True,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                    "confidence": 0.69,
                },
                {
                    "type": "workout",
                    "body_text": "Went for a run",
                    "parsed_data": {"log_type": "workout"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 2


async def test_rebuild_recreates_a_high_confidence_record_once(client, auth_headers, db):
    """A manual rebuild clears and re-extracts: one task, never a duplicate."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.models import User
    from app.domains.tasks.models import Task

    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    task_item = ExtractedItem(
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma", "priority": 3},
        confidence=0.70,
    )
    extraction = FullExtractionResult(items=[task_item])

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        first_response = await client.post("/api/journal/2026-05-02/extract", headers=auth_headers)

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [task.title for task in tasks] == ["Call amma"]

    # A manual rebuild is a deterministic replay of the whole entry: the derived
    # row is cleared and re-materialized once. (Identity is not preserved for
    # rows that came straight from extraction rather than an approved proposal.)
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Need to call amma.\n\n---\nStill need to call amma."},
    )
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        second_response = await client.post("/api/journal/2026-05-02/extract", headers=auth_headers)

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert (await client.get("/api/suggestions", headers=auth_headers)).json() == []
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [(task.title, task.priority) for task in tasks] == [("Call amma", 3)]


async def test_reextract_journal_weight_preserves_manual_same_day_record(client, auth_headers, db):
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.models import User
    from app.domains.fitness.weight_models import WeightLog

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    manual = WeightLog(
        user_id=user_id,
        date=date(2026, 5, 3),
        weight_kg=80,
        source_id=None,
        status="confirmed",
    )
    db.add(manual)
    await db.flush()
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Weight was 75kg."},
    )
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="weight",
                body_text="Weight was 75kg",
                parsed_data={"weight_kg": 75},
                confidence=0.90,
            )
        ]
    )

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extracted),
    ):
        await client.post("/api/journal/2026-05-03/extract", headers=auth_headers)
        # Delta flow: a content change gives the second run targets; the manual
        # same-day row must still win over the journal's own weight item.
        await client.put(
            "/api/journal/2026-05-03",
            headers=auth_headers,
            json={"text": "Weight was 75kg.\n\n---\nWeighed again: 75kg."},
        )
        await client.post("/api/journal/2026-05-03/extract", headers=auth_headers)

    rows = (await db.scalars(select(WeightLog).where(WeightLog.user_id == user_id))).all()
    assert [(row.id, row.weight_kg, row.source_id) for row in rows] == [(manual.id, 80, None)]


async def test_manual_weight_takeover_survives_journal_reextraction(client, auth_headers, db):
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.models import User
    from app.domains.fitness.weight_models import WeightLog

    await client.put(
        "/api/journal/2026-05-04",
        headers=auth_headers,
        json={"text": "Weight was 75kg."},
    )
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="weight",
                body_text="Weight was 75kg",
                parsed_data={"weight_kg": 75},
                confidence=0.90,
            )
        ]
    )

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extracted),
    ):
        await client.post("/api/journal/2026-05-04/extract", headers=auth_headers)
        manual_response = await client.post(
            "/api/fitness/weight",
            headers=auth_headers,
            json={"weight_kg": 80, "date": "2026-05-04"},
        )
        # Delta flow: change the text so the re-extract actually runs.
        await client.put(
            "/api/journal/2026-05-04",
            headers=auth_headers,
            json={"text": "Weight was 75kg.\n\n---\nWeighed again: 75kg."},
        )
        await client.post("/api/journal/2026-05-04/extract", headers=auth_headers)

    assert manual_response.status_code == 200
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    rows = (await db.scalars(select(WeightLog).where(WeightLog.user_id == user_id))).all()
    assert [(row.id, row.weight_kg, row.source_id) for row in rows] == [
        (manual_response.json()["id"], 80, None)
    ]


async def test_reextract_high_confidence_learnings_preserve_identity_and_manual_evidence(
    client, auth_headers, db
):
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.learnings.models import Learning, LearningEvidence

    await client.put(
        "/api/journal/2026-05-04",
        headers=auth_headers,
        json={"text": "Small batches help me finish work."},
    )
    small_batches = ExtractedItem(
        type="learning",
        body_text="Small batches help me finish work",
        parsed_data={
            "title": "Use small batches",
            "lesson": "Small batches help me finish work.",
        },
        confidence=0.90,
    )
    close_loops = ExtractedItem(
        type="learning",
        body_text="Closing loops lowers my stress",
        parsed_data={
            "title": "Close loops",
            "lesson": "Closing loops lowers my stress.",
        },
        confidence=0.90,
    )
    first_extraction = FullExtractionResult(items=[small_batches, close_loops])
    second_extraction = FullExtractionResult(items=[close_loops, small_batches])

    # A multi-item batch now runs the intra-batch duplicate judge even with no
    # prior context; stub it so this test never reaches a real model.
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=first_extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(new_index=0),
                    JudgeDecision(new_index=1),
                ]
            ),
        ),
    ):
        await client.post("/api/journal/2026-05-04/extract", headers=auth_headers)

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    first_rows = (await db.scalars(select(Learning).where(Learning.user_id == user_id))).all()
    first_by_title = {row.title: row.id for row in first_rows}
    close_loops_id = first_by_title["Close loops"]
    small_batches_id = first_by_title["Use small batches"]
    evidence_response = await client.post(
        f"/api/learnings/{close_loops_id}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-05-05",
            "polarity": "followed",
            "summary": "Closed a lingering loop manually.",
        },
    )

    # Delta flow: append text so the re-extract has targets. The judge matches
    # each item against its materialized Learning record, so identity survives
    # without a delete-and-recreate.
    await client.put(
        "/api/journal/2026-05-04",
        headers=auth_headers,
        json={"text": "Small batches help me finish work.\n\n---\nClosing loops lowers my stress."},
    )
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=second_extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=None,
                        matched_record={"kind": "learning", "id": close_loops_id},
                    ),
                    JudgeDecision(
                        new_index=1,
                        match_id=None,
                        matched_record={"kind": "learning", "id": small_batches_id},
                    ),
                ]
            ),
        ),
    ):
        await client.post("/api/journal/2026-05-04/extract", headers=auth_headers)

    assert evidence_response.status_code == 200
    rows = (await db.scalars(select(Learning).where(Learning.user_id == user_id))).all()
    second_by_title = {row.title: row.id for row in rows}
    evidence = (
        await db.scalars(select(LearningEvidence).where(LearningEvidence.user_id == user_id))
    ).all()
    assert set(first_by_title) == {"Use small batches", "Close loops"}
    assert second_by_title == first_by_title
    assert [(row.id, row.learning_id, row.input_source_id) for row in evidence] == [
        (evidence_response.json()["id"], close_loops_id, None)
    ]


async def test_reextract_preserves_approved_low_confidence_learning(client, auth_headers, db):
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.learnings.models import Learning
    from app.domains.suggestions.models import Suggestion
    from app.domains.suggestions.service import approve_suggestion

    await client.put(
        "/api/journal/2026-05-05",
        headers=auth_headers,
        json={"text": "Small starts count."},
    )
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="learning",
                body_text="Small starts count",
                parsed_data={
                    "title": "Start small",
                    "lesson": "Small starts count.",
                },
                confidence=0.60,
            )
        ]
    )

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extracted),
    ):
        await client.post("/api/journal/2026-05-05/extract", headers=auth_headers)
        user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
        suggestion = await db.scalar(select(Suggestion).where(Suggestion.user_id == user_id))
        approved = await approve_suggestion(db, suggestion)
        # Delta flow: change the text so the re-extract has targets.
        await client.put(
            "/api/journal/2026-05-05",
            headers=auth_headers,
            json={"text": "Small starts count.\n\n---\nSmall starts still count."},
        )
        with patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=suggestion.id,
                        merge_preferred="existing",
                    )
                ]
            ),
        ):
            await client.post("/api/journal/2026-05-05/extract", headers=auth_headers)

    learning = await db.scalar(select(Learning).where(Learning.user_id == user_id))
    assert learning is not None
    assert learning.id == approved["id"]
    assert learning.title == "Start small"


async def test_extract_without_entry_returns_404(client, auth_headers):
    res = await client.post("/api/journal/2026-01-01/extract", headers=auth_headers)
    assert res.status_code == 404


async def test_re_extract_preserves_existing_pending_via_judge(client, auth_headers):
    """Re-extract does not duplicate pending suggestions; judge skips exact matches."""
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    triage_true = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_one = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"priority": 3, "title": "Call amma"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    # First extract: triage + extract → 1 pending suggestion
    call_count = 0

    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_true)
        return _mock_llm_response(extract_one)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1
    original_id = suggestions.json()[0]["id"]

    # Delta flow: append text so the second run has targets.
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Need to call amma.\n\n---\nStill need to call amma."},
    )

    # Second extract: triage + extract + judge (match, prefer existing) → still 1
    judge_json = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": original_id, "merge_preferred": "existing"}]}
    )
    call_count = 0

    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_true)
        if call_count == 2:
            return _mock_llm_response(extract_one)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    final = await client.get("/api/suggestions", headers=auth_headers)
    assert len(final.json()) == 1
    assert final.json()[0]["id"] == original_id  # same row, not a new one


async def test_extract_sets_extraction_status(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    entry = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert entry.json()["extraction_status"] == "extracted"


async def test_editing_an_extracted_entry_marks_it_stale(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Actually, I need to call amma."},
    )

    entry = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert entry.json()["extraction_status"] == "stale"


async def _extract_with_no_items(client, auth_headers, entry_date: str) -> None:
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(_NO_ITEMS_TRIAGE)):
        res = await client.post(f"/api/journal/{entry_date}/extract", headers=auth_headers)
    assert res.status_code == 200


async def test_identical_rewrite_after_extraction_stays_extracted(client, auth_headers):
    """Staleness is a snapshot comparison, not "any write after extraction"."""
    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    await _extract_with_no_items(client, auth_headers, "2026-05-06")

    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )

    entry = await client.get("/api/journal/2026-05-06", headers=auth_headers)
    assert entry.json()["extraction_status"] == "extracted"


async def test_editing_back_to_the_extracted_text_recovers_extracted(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    await _extract_with_no_items(client, auth_headers, "2026-05-06")

    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "Edited draft."},
    )
    stale = await client.get("/api/journal/2026-05-06", headers=auth_headers)
    assert stale.json()["extraction_status"] == "stale"

    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    recovered = await client.get("/api/journal/2026-05-06", headers=auth_headers)
    assert recovered.json()["extraction_status"] == "extracted"


async def test_extraction_records_the_extracted_content_snapshot(client, auth_headers, db):
    from sqlalchemy import select

    from app.core.models import InputSource

    await client.put(
        "/api/journal/2026-05-06",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    await _extract_with_no_items(client, auth_headers, "2026-05-06")

    entry = await db.scalar(
        select(InputSource).where(
            InputSource.type == "journal",
            InputSource.date == date(2026, 5, 6),
        )
    )
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"
    assert entry.extracted_content == "Just a quiet day."


async def test_list_entry_dates(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Mon"})
    await client.put("/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wed"})
    await client.put("/api/journal/2026-05-02", headers=auth_headers, json={"text": "Fri"})

    res = await client.get(
        "/api/journal/dates?from_date=2026-04-28&to_date=2026-05-02",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == ["2026-04-28", "2026-04-30", "2026-05-02"]


async def test_list_entry_dates_empty_range(client, auth_headers):
    res = await client.get(
        "/api/journal/dates?from_date=2026-01-01&to_date=2026-01-07",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == []


async def test_list_entry_dates_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "dates1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "dates2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1"})
    await client.put("/api/journal/2026-05-02", headers=h2, json={"text": "U2"})

    res1 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h1
    )
    res2 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h2
    )
    assert res1.json()["dates"] == ["2026-05-01"]
    assert res2.json()["dates"] == ["2026-05-02"]


async def test_extraction_routes_reflection_to_goal_progress(client, auth_headers):
    """A reflective journal entry about goal progress should NOT create a task suggestion."""
    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    goal_id = goal_res.json()["id"]

    # Save journal entry
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={
            "text": "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2"
        },
    )

    # Mock LLM to return goal_progress + sleep (NOT task)
    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
            "has_goal_progress": True,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "goal_progress",
                    "body_text": "Made lovely progress on Jarvis today",
                    "parsed_data": {"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
                    "goal_id": goal_id,
                    "confidence": 0.69,
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-02/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    # Verify suggestions: should have goal_progress and sleep, NOT task
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    types = [s["type"] for s in suggestions.json()]
    assert "goal_progress" in types
    assert "sleep" in types
    assert "task" not in types


# ========================================================================
# Re-extract Dedup Tests (Task 5)
# ========================================================================


async def test_re_extract_no_existing_creates_all_new(client, auth_headers):
    """With no pre-existing rows the judge only hunts intra-batch duplicates.

    Two genuinely distinct items therefore still create two suggestions.
    """
    from app.ai.schemas import JudgeDecision

    await client.put(
        "/api/journal/2026-05-10",
        headers=auth_headers,
        json={"text": "Buy groceries. Drink water."},
    )

    triage = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Buy groceries",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                    "confidence": 0.69,
                },
                {
                    "type": "task",
                    "body_text": "Drink water",
                    "parsed_data": {"priority": 4},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0

    async def mock_calls(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage)
        return _mock_llm_response(extract)

    judge_mock = AsyncMock(
        return_value=[
            JudgeDecision(new_index=0),
            JudgeDecision(new_index=1),
        ]
    )
    with (
        patch("app.ai.llm.acompletion", side_effect=mock_calls),
        patch("app.ai.suggestion_judge.SuggestionJudge.judge", judge_mock),
    ):
        res = await client.post("/api/journal/2026-05-10/extract", headers=auth_headers)

    assert judge_mock.await_count == 1  # multi-item batch: intra-run check runs
    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    sugs = await client.get("/api/suggestions", headers=auth_headers)
    assert len(sugs.json()) == 2


async def test_re_extract_skips_duplicate_of_pending(client, auth_headers):
    """
    Judge identifies existing=pending as a match with merge_preferred=existing.
    The pending suggestion is preserved; no new suggestion is created.
    """
    await client.put(
        "/api/journal/2026-05-11",
        headers=auth_headers,
        json={"text": "Call dentist tomorrow."},
    )

    triage = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_v1 = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call dentist tomorrow",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )
    extract_v2 = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call dentist tomorrow",
                    "parsed_data": {"priority": 3},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0
    first_extract_done = False

    async def mock_llm(**kwargs):
        nonlocal call_count, first_extract_done
        call_count += 1
        # Check if this is a judge call FIRST (before count-based logic)
        messages = kwargs.get("messages", [])
        prompt_text = json.dumps(messages)
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            # Mock judge response: match found, prefer existing
            sugs_res = await client.get("/api/suggestions", headers=auth_headers)
            first_id = sugs_res.json()[0]["id"]
            judge = json.dumps(
                {
                    "decisions": [
                        {
                            "new_index": 0,
                            "match_id": first_id,
                            "merge_preferred": "existing",
                        }
                    ]
                }
            )
            return _mock_llm_response(judge)
        # Otherwise use content-based detection
        if "has_tasks" in prompt_text or "has_fitness" in prompt_text:
            return _mock_llm_response(triage)
        # Default: extract response - use flag to determine version
        if not first_extract_done:
            return _mock_llm_response(extract_v1)
        return _mock_llm_response(extract_v2)

    with patch("app.ai.llm.acompletion", side_effect=mock_llm):
        await client.post("/api/journal/2026-05-11/extract", headers=auth_headers)
        sugs1 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs1.json()) == 1
        original_id = sugs1.json()[0]["id"]
        original_text = sugs1.json()[0]["body_text"]

        call_count = 0
        first_extract_done = True
        # Delta flow: append text so the second run has targets.
        await client.put(
            "/api/journal/2026-05-11",
            headers=auth_headers,
            json={"text": "Call dentist tomorrow.\n\n---\nStill need the dentist."},
        )
        await client.post("/api/journal/2026-05-11/extract", headers=auth_headers)

        sugs2 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs2.json()) == 1
        assert sugs2.json()[0]["id"] == original_id
        assert sugs2.json()[0]["body_text"] == original_text


async def test_re_extract_updates_pending_in_place_when_new_preferred(client, auth_headers):
    """
    Judge identifies a match with merge_preferred=new. The pending suggestion
    is updated in place with the new body_text/parsed_data.
    """
    await client.put(
        "/api/journal/2026-05-12",
        headers=auth_headers,
        json={"text": "Run 3 miles."},
    )

    triage = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": True,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_v1 = json.dumps(
        {
            "items": [
                {
                    "type": "workout",
                    "body_text": "Run 3 miles",
                    "parsed_data": {"activity": "running", "distance": 3},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )
    extract_v2 = json.dumps(
        {
            "items": [
                {
                    "type": "workout",
                    "body_text": "Run 5 miles instead",
                    "parsed_data": {"activity": "running", "distance": 5},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0
    first_extract_done = False

    async def mock_llm(**kwargs):
        nonlocal call_count, first_extract_done
        call_count += 1
        # Check if this is a judge call FIRST
        messages = kwargs.get("messages", [])
        prompt_text = json.dumps(messages)
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            sugs_res = await client.get("/api/suggestions", headers=auth_headers)
            first_id = sugs_res.json()[0]["id"]
            judge = json.dumps(
                {
                    "decisions": [
                        {
                            "new_index": 0,
                            "match_id": first_id,
                            "merge_preferred": "new",
                        }
                    ]
                }
            )
            return _mock_llm_response(judge)
        # Otherwise use content-based detection
        if "has_tasks" in prompt_text or "has_fitness" in prompt_text:
            return _mock_llm_response(triage)
        # Extraction calls - use flag to determine which version
        if not first_extract_done:
            return _mock_llm_response(extract_v1)
        return _mock_llm_response(extract_v2)

    with patch("app.ai.llm.acompletion", side_effect=mock_llm):
        await client.post("/api/journal/2026-05-12/extract", headers=auth_headers)
        sugs1 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs1.json()) == 1
        original_id = sugs1.json()[0]["id"]
        assert sugs1.json()[0]["body_text"] == "Run 3 miles"

        call_count = 0
        first_extract_done = True
        # Delta flow: append text so the second run has targets.
        await client.put(
            "/api/journal/2026-05-12",
            headers=auth_headers,
            json={"text": "Run 3 miles.\n\n---\nActually, run 5 miles instead."},
        )
        await client.post("/api/journal/2026-05-12/extract", headers=auth_headers)

        sugs2 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs2.json()) == 1
        assert sugs2.json()[0]["id"] == original_id
        assert sugs2.json()[0]["body_text"] == "Run 5 miles instead"
        assert sugs2.json()[0]["parsed_data"]["distance"] == 5


async def test_re_extract_does_not_resurrect_dismissed(client, auth_headers):
    """
    User dismisses a suggestion. Re-extract yields the same item again.
    Judge finds a match (dismissed). The dismissed suggestion is NOT resurrected
    or duplicated. Suggestion list remains empty.
    """
    await client.put(
        "/api/journal/2026-05-13",
        headers=auth_headers,
        json={"text": "Take vitamins."},
    )

    triage = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Take vitamins",
                    "parsed_data": {"priority": 5},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0
    dismissed_id = None

    async def mock_llm(**kwargs):
        nonlocal call_count, dismissed_id
        call_count += 1
        # Check if this is a judge call FIRST
        messages = kwargs.get("messages", [])
        prompt_text = json.dumps(messages)
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            # Return the dismissed suggestion ID
            judge = json.dumps(
                {
                    "decisions": [
                        {
                            "new_index": 0,
                            "match_id": dismissed_id,
                            "merge_preferred": "existing",
                        }
                    ]
                }
            )
            return _mock_llm_response(judge)
        # Otherwise use content-based detection
        if "has_tasks" in prompt_text:
            return _mock_llm_response(triage)
        return _mock_llm_response(extract)

    with patch("app.ai.llm.acompletion", side_effect=mock_llm):
        await client.post("/api/journal/2026-05-13/extract", headers=auth_headers)
        sugs1 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs1.json()) == 1
        sug_id = sugs1.json()[0]["id"]
        dismissed_id = sug_id  # Save for later use in judge mock

        # Dismiss
        await client.post(f"/api/suggestions/{sug_id}/dismiss", headers=auth_headers)
        sugs_after_dismiss = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs_after_dismiss.json()) == 0

        # Re-extract
        call_count = 0
        # Delta flow: append text so the re-extract has targets.
        await client.put(
            "/api/journal/2026-05-13",
            headers=auth_headers,
            json={"text": "Take vitamins.\n\n---\nStill taking vitamins."},
        )
        await client.post("/api/journal/2026-05-13/extract", headers=auth_headers)

        sugs_final = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs_final.json()) == 0  # still dismissed, no new suggestion


async def test_re_extract_genuinely_new_item_creates_suggestion(client, auth_headers):
    """
    Re-extract yields a genuinely new item (no match). Judge returns match_id=null.
    A new suggestion is created alongside any existing ones.
    """
    await client.put(
        "/api/journal/2026-05-14",
        headers=auth_headers,
        json={"text": "Meditate. Walk."},
    )

    triage = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": True,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": True,
            "has_events": False,
        }
    )
    extract_v1 = json.dumps(
        {
            "items": [
                {
                    "type": "mental",
                    "body_text": "Meditate",
                    "parsed_data": {"session_type": "meditation", "duration_minutes": 10},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )
    extract_v2 = json.dumps(
        {
            "items": [
                {
                    "type": "mental",
                    "body_text": "Meditate",
                    "parsed_data": {"session_type": "meditation", "duration_minutes": 10},
                    "goal_id": None,
                    "confidence": 0.69,
                },
                {
                    "type": "workout",
                    "body_text": "Walk outside",
                    "parsed_data": {"activity": "walking"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    call_count = 0
    first_extract_done = False

    async def mock_llm(**kwargs):
        nonlocal call_count, first_extract_done
        call_count += 1
        # Check if this is a judge call FIRST
        messages = kwargs.get("messages", [])
        prompt_text = json.dumps(messages)
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            sugs_res = await client.get("/api/suggestions", headers=auth_headers)
            first_id = sugs_res.json()[0]["id"]
            judge = json.dumps(
                {
                    "decisions": [
                        {
                            "new_index": 0,
                            "match_id": first_id,
                            "merge_preferred": "existing",
                        },
                        {
                            "new_index": 1,
                            "match_id": None,
                            "merge_preferred": None,
                        },
                    ]
                }
            )
            return _mock_llm_response(judge)
        # Otherwise use content-based detection
        if (
            "has_tasks" in prompt_text
            or "has_fitness" in prompt_text
            or "has_mental" in prompt_text
        ):
            return _mock_llm_response(triage)
        if not first_extract_done:
            return _mock_llm_response(extract_v1)
        return _mock_llm_response(extract_v2)

    with patch("app.ai.llm.acompletion", side_effect=mock_llm):
        await client.post("/api/journal/2026-05-14/extract", headers=auth_headers)
        sugs1 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs1.json()) == 1

        call_count = 0
        first_extract_done = True
        # Delta flow: append text so the second run has targets.
        await client.put(
            "/api/journal/2026-05-14",
            headers=auth_headers,
            json={"text": "Meditate. Walk.\n\n---\nWalked outside too."},
        )
        await client.post("/api/journal/2026-05-14/extract", headers=auth_headers)

        sugs2 = await client.get("/api/suggestions", headers=auth_headers)
        assert len(sugs2.json()) == 2
        types = [s["type"] for s in sugs2.json()]
        assert "mental" in types
        assert "workout" in types


async def test_re_extract_logs_judge_audit_entry(client, auth_headers, db):
    """A judge call should produce an AiAuditLog with action_type='judge'."""
    from sqlalchemy import select

    from app.domains.audit.models import AiAuditLog

    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Call amma."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"title": "Call amma"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    # First extract creates 1 suggestion
    call_count = 0

    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    before = await client.get("/api/suggestions", headers=auth_headers)
    pending_id = before.json()[0]["id"]

    # Delta flow: append text so the re-extract has targets.
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Call amma.\n\n---\nStill need to call amma."},
    )

    judge_json = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": pending_id, "merge_preferred": "existing"}]}
    )
    call_count = 0

    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    result = await db.execute(select(AiAuditLog).where(AiAuditLog.action_type == "judge"))
    judge_logs = list(result.scalars().all())
    assert len(judge_logs) == 1
    output = judge_logs[0].output_data
    assert output["skipped_pending"] == 1
    assert output["new_created"] == 0


# ---- Delta extraction (#213) ----


async def test_automatic_reextract_with_unchanged_content_is_a_noop(client, auth_headers, db):
    """Unchanged content yields no targets, so no LLM call happens at all."""
    await client.put(
        "/api/journal/2026-05-30",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    with patch(
        "app.ai.llm.acompletion", return_value=_mock_llm_response(_NO_ITEMS_TRIAGE)
    ) as first_mock:
        first = await client.post("/api/journal/2026-05-30/extract", headers=auth_headers)

    assert first.status_code == 200
    assert first_mock.call_count == 1  # triage only

    # The automatic path is what skips unchanged content; the endpoint below is
    # a deliberate full rebuild, so pin the delta seam directly.
    from sqlalchemy import select

    from app.core.models import User
    from app.domains.journal.service import get_entry, trigger_extraction

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    entry = await get_entry(db, user_id, date(2026, 5, 30))
    assert entry is not None
    with patch("app.ai.llm.acompletion") as second_mock:
        count = await trigger_extraction(db, user_id, entry)

    assert count == 0
    assert second_mock.call_count == 0
    assert (await client.get("/api/suggestions", headers=auth_headers)).json() == []


async def test_same_intent_in_two_appends_creates_one_suggestion(client, auth_headers):
    """A second run whose item duplicates a pending suggestion adds no new row."""
    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision

    await client.put(
        "/api/journal/2026-05-31",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    item = ExtractedItem(
        type="task", body_text="Call amma", parsed_data={"title": "Call amma"}, confidence=0.69
    )
    extraction = FullExtractionResult(items=[item])

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        await client.post("/api/journal/2026-05-31/extract", headers=auth_headers)

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1
    original_id = suggestions.json()[0]["id"]

    await client.put(
        "/api/journal/2026-05-31",
        headers=auth_headers,
        json={"text": "Need to call amma.\n\n---\nCall amma again tonight."},
    )
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=original_id,
                        merge_preferred="existing",
                    )
                ]
            ),
        ),
    ):
        res = await client.post("/api/journal/2026-05-31/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 0
    final = await client.get("/api/suggestions", headers=auth_headers)
    assert len(final.json()) == 1
    assert final.json()[0]["id"] == original_id


async def test_high_confidence_item_matching_existing_record_is_skipped(client, auth_headers, db):
    """A high-confidence task is a real row; a repeat must not create a second one."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.tasks.models import Task

    await client.put(
        "/api/journal/2026-06-03",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    item = ExtractedItem(
        type="task", body_text="Call amma", parsed_data={"title": "Call amma"}, confidence=0.85
    )
    extraction = FullExtractionResult(items=[item])

    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        await client.post("/api/journal/2026-06-03/extract", headers=auth_headers)

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [task.title for task in tasks] == ["Call amma"]
    task_id = tasks[0].id

    await client.put(
        "/api/journal/2026-06-03",
        headers=auth_headers,
        json={"text": "Need to call amma.\n\n---\nCalled amma - will call again."},
    )
    # The automatic (delta) path is what must recognise the record; the manual
    # endpoint is a rebuild that clears and replays, so it is not the seam here.
    from app.domains.journal.service import get_entry, trigger_extraction

    entry = await get_entry(db, user_id, date(2026, 6, 3))
    assert entry is not None
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=None,
                        matched_record={"kind": "task", "id": task_id},
                    )
                ]
            ),
        ),
    ):
        count = await trigger_extraction(db, user_id, entry)
        await db.commit()

    assert count == 0
    assert (await client.get("/api/suggestions", headers=auth_headers)).json() == []
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [(task.id, task.title) for task in tasks] == [(task_id, "Call amma")]


async def test_cross_day_task_match_is_staged_for_review(client, auth_headers, db):
    """A task from an earlier day is shown as a pending duplicate, never re-created."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Call amma"})
    assert created.status_code == 200
    task_id = created.json()["id"]
    task_ref = created.json()["reference_number"]

    await client.put(
        "/api/journal/2026-06-04",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    item = ExtractedItem(
        type="task", body_text="Call amma", parsed_data={"title": "Call amma"}, confidence=0.69
    )
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=FullExtractionResult(items=[item])),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=None,
                        matched_record={"kind": "task", "id": task_id},
                    )
                ]
            ),
        ),
    ):
        res = await client.post("/api/journal/2026-06-04/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 1
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [(task.id, task.title) for task in tasks] == [(task_id, "Call amma")]

    suggestions = (await db.scalars(select(Suggestion).where(Suggestion.user_id == user_id))).all()
    assert len(suggestions) == 1
    staged = suggestions[0]
    assert staged.status == "pending"
    assert staged.type == "task"
    assert staged.body_text == "Call amma"
    assert staged.parsed_data["similar_task"] == {
        "id": task_id,
        "reference_number": task_ref,
        "title": "Call amma",
        "status": "confirmed",
    }


async def test_edited_measurement_replaces_the_existing_row(client, auth_headers, db):
    """Editing a measured value replaces the materialized row instead of duplicating it."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.sleep.models import SleepLog

    await client.put(
        "/api/journal/2026-06-05",
        headers=auth_headers,
        json={"text": "Slept 8 hours."},
    )
    first_item = ExtractedItem(
        type="sleep",
        body_text="Slept 8 hours",
        parsed_data={"bed_time": "23:00", "wake_time": "07:00"},
        confidence=0.90,
    )
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[first_item])),
    ):
        await client.post("/api/journal/2026-06-05/extract", headers=auth_headers)

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    rows = (await db.scalars(select(SleepLog).where(SleepLog.user_id == user_id))).all()
    assert len(rows) == 1
    original_id = rows[0].id

    await client.put(
        "/api/journal/2026-06-05",
        headers=auth_headers,
        json={"text": "Slept 5 hours."},
    )
    second_item = ExtractedItem(
        type="sleep",
        body_text="Slept 5 hours",
        parsed_data={"bed_time": "01:00", "wake_time": "06:00"},
        confidence=0.90,
    )
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=FullExtractionResult(items=[second_item])),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(
                        new_index=0,
                        match_id=None,
                        matched_record={"kind": "sleep", "id": original_id},
                        merge_preferred="new",
                    )
                ]
            ),
        ),
    ):
        res = await client.post("/api/journal/2026-06-05/extract", headers=auth_headers)

    assert res.status_code == 200
    rows = (await db.scalars(select(SleepLog).where(SleepLog.user_id == user_id))).all()
    assert len(rows) == 1
    assert rows[0].id != original_id
    assert rows[0].bed_time.strftime("%H:%M") == "01:00"
    assert rows[0].wake_time.strftime("%H:%M") == "06:00"


async def test_judge_failure_retries_then_aborts_without_creating_anything(
    client, auth_headers, db
):
    """A judge outage is retried three times, then aborts with nothing created."""
    from sqlalchemy import select

    from app.core.models import InputSource

    await client.put(
        "/api/journal/2026-06-06",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    triage = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_v1 = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"title": "Call amma"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )
    extract_v2 = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Email bhabhi",
                    "parsed_data": {"title": "Email bhabhi"},
                    "goal_id": None,
                    "confidence": 0.69,
                },
            ]
        }
    )

    judge_attempts = 0

    async def failing_llm(**kwargs):
        nonlocal judge_attempts
        prompt_text = json.dumps(kwargs.get("messages", []))
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            judge_attempts += 1
            raise RuntimeError("judge boom")
        if "has_tasks" in prompt_text:
            return _mock_llm_response(triage)
        return _mock_llm_response(extract_v1)

    with patch("app.ai.llm.acompletion", side_effect=failing_llm):
        first = await client.post("/api/journal/2026-06-06/extract", headers=auth_headers)
    assert first.status_code == 200
    assert first.json()["suggestion_count"] == 1
    assert judge_attempts == 0

    await client.put(
        "/api/journal/2026-06-06",
        headers=auth_headers,
        json={"text": "Need to call amma.\n\n---\nNeed to email bhabhi."},
    )

    async def failing_judge(**kwargs):
        nonlocal judge_attempts
        prompt_text = json.dumps(kwargs.get("messages", []))
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            judge_attempts += 1
            raise RuntimeError("judge boom")
        if "has_tasks" in prompt_text:
            return _mock_llm_response(triage)
        return _mock_llm_response(extract_v2)

    # The unhandled exception is re-raised by ASGITransport by default; opt out
    # so the 500 response the app produced can be asserted. The dependency
    # override (shared `db` session) is installed on the app itself, so this
    # client sees the same state as `client`.
    from httpx import ASGITransport, AsyncClient

    from app.main import app as fastapi_app

    with patch("app.ai.llm.acompletion", side_effect=failing_judge):
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as raw_client:
            failed = await raw_client.post("/api/journal/2026-06-06/extract", headers=auth_headers)

    assert failed.status_code == 500
    assert judge_attempts == 3  # 3 attempts total, then abort

    entry = await db.scalar(
        select(InputSource).where(
            InputSource.type == "journal",
            InputSource.date == date(2026, 6, 6),
        )
    )
    await db.refresh(entry)
    assert entry.extraction_status == "failed"
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1  # nothing new was created
    assert suggestions.json()[0]["body_text"] == "Call amma"

    async def succeeding_llm(**kwargs):
        nonlocal judge_attempts
        prompt_text = json.dumps(kwargs.get("messages", []))
        if "existing:" in prompt_text and "new_items:" in prompt_text:
            judge_attempts += 1
            return _mock_llm_response(json.dumps({"decisions": [{"new_index": 0}]}))
        if "has_tasks" in prompt_text:
            return _mock_llm_response(triage)
        return _mock_llm_response(extract_v2)

    with patch("app.ai.llm.acompletion", side_effect=succeeding_llm):
        retry = await client.post("/api/journal/2026-06-06/extract", headers=auth_headers)

    assert retry.status_code == 200
    assert retry.json()["suggestion_count"] == 1
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert sorted(s["body_text"] for s in suggestions.json()) == ["Call amma", "Email bhabhi"]


async def test_intra_run_duplicate_items_are_deduped(client, auth_headers):
    """The engine returning the same item twice creates one suggestion."""
    from app.ai.schemas import ExtractedItem, FullExtractionResult

    await client.put(
        "/api/journal/2026-06-07",
        headers=auth_headers,
        json={"text": "Buy milk."},
    )
    item = ExtractedItem(
        type="task", body_text="Buy milk", parsed_data={"title": "Buy milk"}, confidence=0.69
    )
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[item, item])),
    ):
        res = await client.post("/api/journal/2026-06-07/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 1
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1


# ---- Declared effects ----


async def test_save_declares_journal_effect(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "").split(",")
    assert "journal" in effects


# ---- Device-token write (ADR-0029, #146) ----


async def _pair_device(client, user_token: str) -> tuple[str, str]:
    """Return (raw_device_token, device_id) paired to the JWT's user."""
    headers = {"Authorization": f"Bearer {user_token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post("/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"})
    ).json()
    return exch["token"], exch["device_id"]


async def test_save_accepts_device_token(client):
    """The #138 Android fallback writes under a paired device token, not a JWT."""
    register = await client.post(
        "/api/auth/register",
        json={"email": "device@example.com", "password": "secret123", "name": "Device"},
    )
    device_token, _device_id = await _pair_device(client, register.json()["token"])

    res = await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_token}"},
        json={"text": "Captured from the phone without a login."},
    )

    assert res.status_code == 200, res.text
    assert res.json()["input_source_id"] is not None
    assert res.json()["saved_at"] is not None


async def test_device_token_write_is_scoped_to_the_device_user(client, auth_headers):
    """A device-token write lands on `device.user_id`, invisible to other users."""
    # auth_headers registers test@example.com; the device pairs to that same user.
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    device_token, _device_id = await _pair_device(client, token)

    await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_token}"},
        json={"text": "Written over the device token."},
    )

    # The owning user (JWT) sees the entry...
    owner = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert owner.status_code == 200
    assert owner.json()["text"] == "Written over the device token."

    # ...another user does not.
    other = await client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": "secret123", "name": "Other"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    assert (await client.get("/api/journal/2026-05-01", headers=other_headers)).status_code == 404


async def test_save_rejects_bad_device_token(client):
    register = await client.post(
        "/api/auth/register",
        json={"email": "badtoken@example.com", "password": "secret123", "name": "Bad"},
    )
    _device_token, device_id = await _pair_device(client, register.json()["token"])

    res = await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_id}.wrong"},
        json={"text": "Should not save."},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid token"


# --- #217: talk about an existing task's priority becomes a proposal ----------

# Triage that routes the entry to the task_action block, so the prompt carries
# the ACTIVE TASKS list the extraction can reference a task from.
_TASK_ACTION_TRIAGE = {
    "has_tasks": False,
    "has_fitness": False,
    "has_nutrition": False,
    "has_sleep": False,
    "has_mental": False,
    "has_events": False,
    "has_goal_progress": False,
    "has_task_action": True,
    "has_journal_reflection": False,
    "has_physical_health_issues": False,
    "has_mental_health_issues": False,
}

_PRIORITY_MENTION = (
    "The client proposal is becoming urgent — it matters more than anything else this week."
)


def _queued_extraction(triage: dict, extraction: dict):
    """Triage, then extraction, then no-match judge decisions if one is asked."""
    calls = 0

    async def _acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _mock_llm_response(json.dumps(triage))
        if calls == 2:
            return _mock_llm_response(json.dumps(extraction))
        return _mock_llm_response(json.dumps({"decisions": []}))

    return _acompletion


async def _mention_existing_task(client, auth_headers, db, items_for, triage=_TASK_ACTION_TRIAGE):
    """Seed an active task, save a priority mention about it, run extraction."""
    from sqlalchemy import select

    from app.core.models import User
    from app.domains.tasks.models import Task

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    task = Task(
        user_id=user_id,
        title="Finish the client proposal",
        priority=3,
        effort_category="admin",
        status="confirmed",
    )
    db.add(task)
    await db.flush()

    await client.put(
        "/api/journal/2026-05-30",
        headers=auth_headers,
        json={"text": _PRIORITY_MENTION},
    )

    extraction = {"items": items_for(task.id)}
    with patch("app.ai.llm.acompletion", side_effect=_queued_extraction(triage, extraction)):
        res = await client.post("/api/journal/2026-05-30/extract", headers=auth_headers)

    return user_id, task, res


def _task_update_item(task_id: str, confidence: float = 0.6) -> dict:
    """The parsed_data shape the `task_update` materializer consumes."""
    return {
        "type": "task_update",
        "body_text": "The client proposal is becoming urgent",
        "parsed_data": {
            "target_task_id": task_id,
            "priority": 1,
            "effort_category": "deep_work",
            "estimated_minutes": 120,
        },
        "goal_id": None,
        "confidence": confidence,
    }


async def test_journal_mention_of_existing_task_emits_task_update_proposal(
    client, auth_headers, db
):
    """Priority talk stages a task_update about the task — the task itself stays put."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion

    user_id, task, res = await _mention_existing_task(
        client, auth_headers, db, lambda task_id: [_task_update_item(task_id)]
    )

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1

    suggestions = (await db.scalars(select(Suggestion).where(Suggestion.user_id == user_id))).all()
    assert [suggestion.type for suggestion in suggestions] == ["task_update"]
    proposal = suggestions[0]
    assert proposal.status == "pending"
    assert proposal.parsed_data["target_task_id"] == task.id
    assert proposal.parsed_data["priority"] == 1
    assert proposal.parsed_data["effort_category"] == "deep_work"

    # Approval-only: nothing moved on the task itself.
    await db.refresh(task)
    assert (task.priority, task.effort_category, task.status) == (3, "admin", "confirmed")


async def test_high_confidence_task_update_still_stages_only(client, auth_headers, db):
    """A task update is a proposal, so confidence never bypasses the bell."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion

    user_id, task, res = await _mention_existing_task(
        client,
        auth_headers,
        db,
        lambda task_id: [_task_update_item(task_id, confidence=0.95)],
    )

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 1
    proposal = await db.scalar(
        select(Suggestion).where(Suggestion.user_id == user_id, Suggestion.type == "task_update")
    )
    assert proposal is not None
    assert proposal.status == "pending"
    await db.refresh(task)
    assert (task.priority, task.effort_category, task.estimated_minutes) == (3, "admin", None)


async def test_approving_the_task_update_applies_it_to_the_task(client, auth_headers, db):
    """Approving the proposal is what finally moves the referenced task."""
    from sqlalchemy import select

    from app.domains.suggestions.models import Suggestion

    user_id, task, res = await _mention_existing_task(
        client, auth_headers, db, lambda task_id: [_task_update_item(task_id)]
    )
    assert res.status_code == 200, res.text
    proposal = await db.scalar(
        select(Suggestion).where(Suggestion.user_id == user_id, Suggestion.type == "task_update")
    )
    assert proposal is not None

    approve = await client.post(f"/api/suggestions/{proposal.id}/approve", headers=auth_headers)

    assert approve.status_code == 200, approve.text
    assert approve.json()["approved"] is True
    await db.refresh(task)
    assert task.priority == 1
    assert task.effort_category == "deep_work"
    assert task.estimated_minutes == 120
    assert task.ai_reasoning == "The client proposal is becoming urgent"
    await db.refresh(proposal)
    assert proposal.status == "approved"


async def test_journal_mention_with_no_proposal_creates_nothing(client, auth_headers, db):
    """A mention that carries no worthwhile change yields no item at all."""
    from sqlalchemy import func, select

    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    user_id, task, res = await _mention_existing_task(client, auth_headers, db, lambda task_id: [])

    assert res.status_code == 200, res.text
    assert res.json()["suggestion_count"] == 0
    assert (
        await db.scalar(
            select(func.count()).select_from(Suggestion).where(Suggestion.user_id == user_id)
        )
    ) == 0
    # No duplicate task, and the existing one is untouched.
    titles = (await db.scalars(select(Task.title).where(Task.user_id == user_id))).all()
    assert titles == ["Finish the client proposal"]
    await db.refresh(task)
    assert (task.priority, task.effort_category, task.status) == (3, "admin", "confirmed")


# ---- append_entry service (backs the Assistant's journal.append Capability) ----


async def test_append_entry_joins_with_a_separator_and_creates_missing(db, sample_user):
    from app.domains.journal import service as journal_service

    entry_date = date(2026, 6, 1)

    created = await journal_service.append_entry(db, sample_user.id, entry_date, "First.")
    assert created.content == "First."

    extended = await journal_service.append_entry(db, sample_user.id, entry_date, "Second.")
    assert extended.id == created.id
    assert extended.content == "First.\n\n---\nSecond."


async def test_append_entry_marks_an_extracted_entry_stale(db, sample_user):
    from app.domains.journal import service as journal_service

    entry_date = date(2026, 6, 1)
    entry = await journal_service.append_entry(db, sample_user.id, entry_date, "First.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.flush()

    updated = await journal_service.append_entry(db, sample_user.id, entry_date, "Second.")

    assert updated.extraction_status == "stale"


async def test_concurrent_upserts_converge_to_one_entry(db, sample_user):
    """Two racing writers converge on one row: same id, one row in the table."""
    from sqlalchemy import func, select

    from app.core.models import InputSource
    from app.domains.journal import service as journal_service
    from tests.conftest import test_session

    entry_date = date(2026, 6, 2)
    async with test_session() as db2:
        first, second = await asyncio.gather(
            journal_service.upsert_entry(db, sample_user.id, entry_date, "First writer."),
            journal_service.upsert_entry(db2, sample_user.id, entry_date, "Second writer."),
        )
        await db.flush()
        await db2.flush()

        assert first.id == second.id
        count = await db.scalar(
            select(func.count())
            .select_from(InputSource)
            .where(
                InputSource.user_id == sample_user.id,
                InputSource.type == "journal",
                InputSource.date == entry_date,
            )
        )

    assert count == 1


async def test_rebuild_preserves_an_approved_task(client, auth_headers, db):
    """AC-4: an approved proposal survives a manual rebuild, exactly once."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.models import User
    from app.domains.tasks.models import Task

    await client.put(
        "/api/journal/2026-07-01",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    item = ExtractedItem(
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma"},
        confidence=0.30,
    )
    extraction = FullExtractionResult(items=[item])
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        await client.post("/api/journal/2026-07-01/extract", headers=auth_headers)

    suggestions = (await client.get("/api/suggestions", headers=auth_headers)).json()
    assert len(suggestions) == 1
    approved = await client.post(
        f"/api/suggestions/{suggestions[0]['id']}/approve", headers=auth_headers
    )
    assert approved.status_code == 200

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [task.title for task in tasks] == ["Call amma"]

    # The rebuild replays the stored parsed_data instead of re-judging the item,
    # so the cleared task comes back once and never doubles.
    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(return_value=[]),
        ),
    ):
        rebuilt = await client.post("/api/journal/2026-07-01/extract", headers=auth_headers)

    assert rebuilt.status_code == 200
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert [task.title for task in tasks] == ["Call amma"]


async def test_rebuild_keeps_a_dismissed_proposal_gone(client, auth_headers, db):
    """A dismissed proposal neither replays nor resurrects on a rebuild."""
    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult, JudgeDecision
    from app.core.models import User
    from app.domains.tasks.models import Task

    await client.put(
        "/api/journal/2026-07-02",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    item = ExtractedItem(
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma"},
        confidence=0.30,
    )
    extraction = FullExtractionResult(items=[item])
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=extraction),
    ):
        await client.post("/api/journal/2026-07-02/extract", headers=auth_headers)

    suggestions = (await client.get("/api/suggestions", headers=auth_headers)).json()
    assert len(suggestions) == 1
    dismissed_id = suggestions[0]["id"]
    response = await client.post(f"/api/suggestions/{dismissed_id}/dismiss", headers=auth_headers)
    assert response.status_code == 200

    with (
        patch(
            "app.ai.extraction.ExtractionEngine.run",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.ai.suggestion_judge.SuggestionJudge.judge",
            AsyncMock(
                return_value=[
                    JudgeDecision(new_index=0, match_id=dismissed_id, merge_preferred=None)
                ]
            ),
        ),
    ):
        rebuilt = await client.post("/api/journal/2026-07-02/extract", headers=auth_headers)

    assert rebuilt.status_code == 200
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    tasks = (await db.scalars(select(Task).where(Task.user_id == user_id))).all()
    assert tasks == []


async def test_rebuild_drops_the_row_of_a_deleted_paragraph(client, auth_headers, db):
    """A paragraph the user deleted takes its derived row with it on rebuild."""
    from sqlalchemy import func, select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.models import User
    from app.domains.fitness.weight_models import WeightLog

    await client.put(
        "/api/journal/2026-07-03",
        headers=auth_headers,
        json={"text": "Weighed in at 75kg this morning."},
    )
    item = ExtractedItem(
        type="weight",
        body_text="Weighed in at 75kg",
        parsed_data={"weight_kg": 75},
        confidence=0.30,
    )
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[item])),
    ):
        await client.post("/api/journal/2026-07-03/extract", headers=auth_headers)

    suggestions = (await client.get("/api/suggestions", headers=auth_headers)).json()
    assert len(suggestions) == 1
    await client.post(f"/api/suggestions/{suggestions[0]['id']}/approve", headers=auth_headers)

    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    count = await db.scalar(
        select(func.count()).select_from(WeightLog).where(WeightLog.user_id == user_id)
    )
    assert count == 1

    await client.put(
        "/api/journal/2026-07-03",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[])),
    ):
        rebuilt = await client.post("/api/journal/2026-07-03/extract", headers=auth_headers)

    assert rebuilt.status_code == 200
    count = await db.scalar(
        select(func.count()).select_from(WeightLog).where(WeightLog.user_id == user_id)
    )
    assert count == 0


async def test_rebuild_declares_effects_for_cleared_and_recreated_resources(
    client, auth_headers, db
):
    """The rebuild tells every surface that its cleared rows were rebuilt."""
    from datetime import date as Date

    from sqlalchemy import select

    from app.ai.schemas import ExtractedItem, FullExtractionResult
    from app.core.effects import begin_effects, drain_effects
    from app.core.models import InputSource, User
    from app.domains.journal.service import get_entry, rebuild_extraction
    from app.domains.suggestions.models import Suggestion

    await client.put(
        "/api/journal/2026-07-04",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    entry = await get_entry(db, user_id, Date(2026, 7, 4))
    assert entry is not None
    db.add(
        Suggestion(
            user_id=user_id,
            input_source_id=entry.id,
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.30,
            status="approved",
        )
    )
    await db.flush()

    item = ExtractedItem(
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma"},
        confidence=0.30,
    )
    begin_effects()
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[item])),
    ):
        await rebuild_extraction(db, user_id, entry)
    effects = drain_effects()
    await db.commit()

    assert "journal" in effects
    assert "tasks" in effects
    assert (
        await db.scalar(select(InputSource.extraction_status).where(InputSource.id == entry.id))
    ) == "extracted"


# ---- Journal-mined coaching candidates across a manual rebuild --------------
#
# Journal mining stages a ``coaching_candidate`` (a different pipeline and copy
# from the extraction engine's items), and approving it creates a task with
# ``source_id = the journal entry``. The rebuild clears that task like any other
# derived row, so the approved candidate must be replayed too — otherwise the
# user's accepted task silently disappears while the candidate stays "approved".


async def _seed_approved_journal_candidate(
    client, auth_headers, db, *, entry_date: date, text: str
):
    """Save an entry, mine it, and approve the candidate the mining staged."""
    from sqlalchemy import select

    from app.core.models import User
    from app.domains.journal.service import get_entry
    from app.domains.suggestions import journal_mining
    from app.domains.suggestions.models import Suggestion

    await client.put(
        f"/api/journal/{entry_date.isoformat()}",
        headers=auth_headers,
        json={"text": text},
    )
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    entry = await get_entry(db, user_id, entry_date)
    assert entry is not None
    mined = await journal_mining.mine_entry(db, user_id, entry, today=entry_date)
    assert mined.kind == "candidate"
    candidate = await db.scalar(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.type == "coaching_candidate",
        )
    )
    assert candidate is not None
    approved = await client.post(f"/api/suggestions/{candidate.id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text
    return user_id, entry, candidate


async def _user_tasks(db, user_id: str):
    from sqlalchemy import select

    from app.domains.tasks.models import Task

    return list((await db.scalars(select(Task).where(Task.user_id == user_id))).all())


def _rebuild_with_no_extracted_items():
    from app.ai.schemas import FullExtractionResult

    return patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(return_value=FullExtractionResult(items=[])),
    )


async def test_rebuild_preserves_an_approved_journal_mined_candidate(client, auth_headers, db):
    """An accepted mined intention keeps its task through a rebuild, once."""
    user_id, _entry, candidate = await _seed_approved_journal_candidate(
        client,
        auth_headers,
        db,
        entry_date=date(2026, 7, 5),
        text="A long day. I'll run tomorrow.",
    )
    tasks = await _user_tasks(db, user_id)
    assert [task.title for task in tasks] == ["run tomorrow"]
    assert tasks[0].due_date == date(2026, 7, 6)

    from app.core.effects import begin_effects, drain_effects
    from app.domains.journal.service import get_entry, rebuild_extraction

    entry = await get_entry(db, user_id, date(2026, 7, 5))
    begin_effects()
    with _rebuild_with_no_extracted_items():
        await rebuild_extraction(db, user_id, entry)
    effects = drain_effects()

    # The cleared task is re-created through the task domain, which declares it.
    assert "tasks" in effects
    tasks = await _user_tasks(db, user_id)
    assert [task.title for task in tasks] == ["run tomorrow"]
    assert tasks[0].due_date == date(2026, 7, 6)
    await db.refresh(candidate)
    assert candidate.status == "approved"


async def test_rebuild_drops_a_candidate_whose_quote_was_deleted(client, auth_headers, db):
    """Deleting the journalled sentence still takes its approved task with it."""
    user_id, _entry, candidate = await _seed_approved_journal_candidate(
        client,
        auth_headers,
        db,
        entry_date=date(2026, 7, 6),
        text="A long day. I'll run tomorrow.",
    )
    assert [task.title for task in await _user_tasks(db, user_id)] == ["run tomorrow"]

    await client.put(
        "/api/journal/2026-07-06",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )
    with _rebuild_with_no_extracted_items():
        rebuilt = await client.post("/api/journal/2026-07-06/extract", headers=auth_headers)

    assert rebuilt.status_code == 200, rebuilt.text
    assert await _user_tasks(db, user_id) == []
    await db.refresh(candidate)
    assert candidate.status == "approved"


async def test_rebuild_of_an_approved_candidate_is_retry_safe(client, auth_headers, db):
    """Rebuilding twice keeps exactly one task, never a duplicate."""
    user_id, _entry, _candidate = await _seed_approved_journal_candidate(
        client,
        auth_headers,
        db,
        entry_date=date(2026, 7, 7),
        text="A long day. I'll run tomorrow.",
    )

    for _ in range(2):
        with _rebuild_with_no_extracted_items():
            rebuilt = await client.post("/api/journal/2026-07-07/extract", headers=auth_headers)
        assert rebuilt.status_code == 200, rebuilt.text
        tasks = await _user_tasks(db, user_id)
        assert [task.title for task in tasks] == ["run tomorrow"]

    assert len(await _user_tasks(db, user_id)) == 1


async def test_rebuild_still_never_replays_a_task_update(client, auth_headers, db):
    """A rebuild must not re-apply a resolved task_update to its target task."""
    from sqlalchemy import select

    from app.core.models import User
    from app.domains.journal.service import get_entry
    from app.domains.suggestions.models import Suggestion
    from app.domains.tasks.models import Task

    await client.put(
        "/api/journal/2026-07-08",
        headers=auth_headers,
        json={"text": "The client proposal is becoming urgent."},
    )
    user_id = await db.scalar(select(User.id).where(User.email == "test@example.com"))
    entry = await get_entry(db, user_id, date(2026, 7, 8))
    assert entry is not None
    task = Task(
        user_id=user_id,
        title="Finish the client proposal",
        priority=3,
        effort_category="admin",
        status="confirmed",
    )
    db.add(task)
    await db.flush()
    db.add(
        Suggestion(
            user_id=user_id,
            input_source_id=entry.id,
            type="task_update",
            body_text="The client proposal is becoming urgent",
            parsed_data={
                "target_task_id": task.id,
                "priority": 1,
                "effort_category": "deep_work",
                "estimated_minutes": 120,
            },
            confidence=0.6,
            status="approved",
        )
    )
    await db.flush()

    with _rebuild_with_no_extracted_items():
        rebuilt = await client.post("/api/journal/2026-07-08/extract", headers=auth_headers)

    assert rebuilt.status_code == 200, rebuilt.text
    await db.refresh(task)
    assert (task.priority, task.effort_category) == (3, "admin")
