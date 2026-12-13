import json
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem
from app.core.models import InputSource
from app.domains.fitness.weight_models import WeightLog
from app.domains.goals.models import GoalProgress
from app.domains.suggestions import service
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task


@pytest.mark.asyncio
async def test_approving_task_update_changes_existing_task(db, sample_user):
    from app.domains.suggestions.service import approve_suggestion
    from app.domains.tasks.models import Task

    task = Task(user_id=sample_user.id, title="Client proposal", priority=3, status="confirmed")
    db.add(task)
    await db.flush()
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task_update",
        body_text="Raise the proposal priority",
        parsed_data={"target_task_id": task.id, "priority": 1, "prefer_tomorrow": True},
    )
    db.add(suggestion)
    await db.flush()

    await approve_suggestion(db, suggestion)

    assert task.priority == 1
    assert task.ai_reasoning == "Raise the proposal priority"
    assert suggestion.status == "approved"


@pytest.mark.asyncio
async def test_approving_tomorrow_candidate_keeps_reviewed_preference(db, sample_user):
    from app.domains.suggestions.service import approve_suggestion

    suggestion = Suggestion(
        user_id=sample_user.id,
        type="tomorrow_candidate",
        body_text="Prepare demo notes tomorrow",
        parsed_data={"prefer_tomorrow": True},
    )
    db.add(suggestion)
    await db.flush()

    result = await approve_suggestion(db, suggestion)

    assert result["table"] == "planner_preference"
    assert suggestion.status == "approved"


async def test_planning_list_and_edit_are_scoped_to_the_journal_date(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_source = InputSource(
        user_id=user_id, type="journal", content="Tonight", date=date(2026, 8, 2)
    )
    other_source = InputSource(
        user_id=user_id, type="journal", content="Earlier", date=date(2026, 8, 1)
    )
    db.add_all([today_source, other_source])
    await db.flush()
    task = Task(user_id=user_id, title="Proposal", status="confirmed")
    db.add(task)
    await db.flush()
    planning = Suggestion(
        user_id=user_id,
        input_source_id=today_source.id,
        type="task_update",
        body_text="Prioritise proposal",
        parsed_data={"target_task_id": task.id, "priority": 2},
    )
    unrelated = Suggestion(
        user_id=user_id,
        input_source_id=other_source.id,
        type="tomorrow_candidate",
        body_text="Old preference",
        parsed_data={"prefer_tomorrow": True},
    )
    db.add_all([planning, unrelated])
    await db.flush()

    listed = await client.get("/api/suggestions/planning?journal_date=2026-08-02", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [planning.id]

    edited = await client.patch(
        f"/api/suggestions/{planning.id}/planning",
        headers=headers,
        json={"priority": 1, "prefer_tomorrow": True},
    )
    assert edited.status_code == 200
    assert edited.json()["parsed_data"] == {
        "target_task_id": task.id,
        "priority": 1,
        "prefer_tomorrow": True,
    }


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "test@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_suggestions(auth_and_user, db):
    headers, user_id = auth_and_user
    s1 = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Call amma at 9pm",
        parsed_data={"priority": 3},
        status="pending",
    )
    s2 = Suggestion(
        user_id=user_id,
        type="workout",
        body_text="Went for a 5k run",
        parsed_data={"log_type": "workout", "exercise_name": "running", "duration_minutes": 30},
        status="pending",
    )
    s3 = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Old dismissed task",
        parsed_data={},
        status="dismissed",
    )
    db.add_all([s1, s2, s3])
    await db.flush()
    return headers, user_id, s1, s2, s3


async def test_list_pending(client, seed_suggestions):
    headers, _, _, _, _ = seed_suggestions
    res = await client.get("/api/suggestions", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    assert data[0]["body_text"] in ("Call amma at 9pm", "Went for a 5k run")


async def test_legacy_suggestion_serializes_null_confidence(client, seed_suggestions):
    headers, _, _, _, _ = seed_suggestions

    response = await client.get("/api/suggestions", headers=headers)

    assert response.status_code == 200
    assert all(item["confidence"] is None for item in response.json())


async def test_high_confidence_weight_saves_without_bell(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="fitness_page",
        content="Weight is 92.6kg",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    outcome = await materialize_or_stage_extracted_item(
        db,
        sample_user.id,
        ExtractedItem(
            type="weight",
            body_text="Weight is 92.6kg",
            parsed_data={"weight_kg": 92.6},
            confidence=0.70,
        ),
        source.id,
    )

    assert outcome.saved is True
    assert outcome.suggestion is None
    assert outcome.record_summary == {"table": "weight", "id": outcome.record.id}
    assert await db.get(WeightLog, outcome.record.id) is outcome.record


async def test_low_confidence_weight_stages_bell_item(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="fitness_page",
        content="Maybe 92.6kg",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    outcome = await materialize_or_stage_extracted_item(
        db,
        sample_user.id,
        ExtractedItem(
            type="weight",
            body_text="Maybe 92.6kg",
            parsed_data={"weight_kg": 92.6},
            confidence=0.69,
        ),
        source.id,
    )

    assert outcome.saved is False
    assert outcome.record is None
    assert outcome.record_summary is None
    assert outcome.suggestion.confidence == 0.69
    assert outcome.suggestion.input_source_id == source.id
    assert await db.scalar(select(WeightLog)) is None


async def test_unknown_extraction_type_is_not_staged(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Unknown",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown extraction type"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="unknown",
                body_text="Unknown",
                parsed_data={},
                confidence=0.10,
            ),
            source.id,
        )

    assert await db.scalar(select(Suggestion)) is None


@pytest.mark.parametrize("confidence", [0.69, 0.90])
async def test_unmaterializable_item_is_not_staged(db, sample_user, confidence):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="fitness_page",
        content="Weight",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    # The typed item schema rejects the missing weight; the item is never staged.
    with pytest.raises(ValueError, match="weight_kg"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="weight",
                body_text="Weight",
                parsed_data={},
                confidence=confidence,
            ),
            source.id,
        )

    assert await db.scalar(select(Suggestion)) is None


async def test_incomplete_low_confidence_task_action_is_not_staged(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Finished it",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(ValueError, match="target_task_id"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="task_action",
                body_text="Finished it",
                parsed_data={"action": "complete", "target_confidence": 0.69},
                confidence=0.69,
            ),
            source.id,
        )

    assert await db.scalar(select(Suggestion)) is None


async def test_incomplete_tomorrow_candidate_is_not_staged(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Maybe tomorrow",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(ValueError, match="prefer_tomorrow"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="tomorrow_candidate",
                body_text="Maybe tomorrow",
                parsed_data={},
                confidence=0.69,
            ),
            source.id,
        )

    assert await db.scalar(select(Suggestion)) is None


async def test_foreign_goal_is_not_exposed_by_staged_suggestion(db, sample_user):
    from app.core.models import User
    from app.domains.goals.models import Goal
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    other = User(email="foreign-goal@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign_goal = Goal(user_id=other.id, name="Private goal", category="personal")
    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Do the thing",
        date=date(2026, 9, 3),
    )
    db.add_all([foreign_goal, source])
    await db.flush()

    with pytest.raises(LookupError, match="Goal not found"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="task",
                body_text="Do the thing",
                parsed_data={"title": "Do the thing"},
                goal_id=foreign_goal.id,
                confidence=0.69,
            ),
            source.id,
        )

    assert await db.scalar(select(Suggestion)) is None


async def test_missing_goal_is_not_used_by_direct_materialization(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Do the thing",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(LookupError, match="Goal not found"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="task",
                body_text="Do the thing",
                parsed_data={"title": "Do the thing"},
                goal_id="missing-goal",
                confidence=0.90,
            ),
            source.id,
        )

    assert await db.scalar(select(Task)) is None
    assert await db.scalar(select(Suggestion)) is None


async def test_task_action_uses_shared_confidence_threshold(db, sample_user, fake_gcs):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    task = Task(user_id=sample_user.id, title="Finish report", status="confirmed")
    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Finished the report",
        date=date(2026, 9, 3),
    )
    db.add_all([task, source])
    await db.flush()

    outcome = await materialize_or_stage_extracted_item(
        db,
        sample_user.id,
        ExtractedItem(
            type="task_action",
            body_text="Finished the report",
            parsed_data={
                "action": "complete",
                "target_task_id": task.id,
                "target_confidence": 0.70,
                "candidate_task_ids": [task.id],
            },
            confidence=0.70,
        ),
        source.id,
    )

    assert outcome.saved is True
    assert outcome.record_summary == {"table": "task_action", "id": task.id}
    assert task.status == "done"


async def test_high_confidence_goal_nudge_applies_existing_materializer(db, sample_user):
    from app.domains.goals.models import Goal
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    goal = Goal(
        user_id=sample_user.id,
        name="Write a book",
        category="projects",
        status="inactive",
    )
    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="I want to get back to my book",
        date=date(2026, 9, 3),
    )
    db.add_all([goal, source])
    await db.flush()

    outcome = await materialize_or_stage_extracted_item(
        db,
        sample_user.id,
        ExtractedItem(
            type="goal_nudge",
            body_text="Resume Write a book",
            parsed_data={"action": "activate", "target_goal_id": goal.id},
            confidence=0.90,
        ),
        source.id,
    )

    assert outcome.saved is True
    assert outcome.record_summary == {"table": "goals", "id": goal.id}
    assert goal.status == "active"


async def test_list_pending_includes_linked_goal_name(client, auth_and_user, db):
    headers, user_id = auth_and_user
    goal_res = await client.post(
        "/api/goals", headers=headers, json={"name": "Build Jarvis", "category": "projects"}
    )
    suggestion = Suggestion(
        user_id=user_id,
        type="goal_progress",
        body_text="Made progress",
        parsed_data={"note": "Made progress"},
        goal_id=goal_res.json()["id"],
    )
    db.add(suggestion)
    await db.flush()

    response = await client.get("/api/suggestions", headers=headers)

    assert response.status_code == 200
    assert response.json()[0]["goal_name"] == "Build Jarvis"


async def _journal_source(db, user_id, source_type="journal"):
    source = InputSource(
        user_id=user_id,
        type=source_type,
        content="I focus better before lunch",
        date=date(2026, 8, 2),
    )
    db.add(source)
    await db.flush()
    return source


def _lesson_item(confidence=0.95):
    return ExtractedItem(
        type="lesson",
        body_text="Focus is better before lunch",
        parsed_data={
            "text": "Focus is better before lunch.",
            "quote": "I focus better before lunch",
        },
        confidence=confidence,
    )


async def test_a_journal_lesson_is_staged_even_at_high_confidence_and_saves_on_approval(
    db, sample_user
):
    from app.domains.memory.models import Memory

    source = await _journal_source(db, sample_user.id)

    outcome = await service.materialize_or_stage_extracted_item(
        db, sample_user.id, _lesson_item(), source.id
    )

    assert outcome.suggestion is not None and not outcome.saved
    assert (await db.execute(select(Memory))).first() is None

    await service.approve_suggestion(db, outcome.suggestion)

    memory = (await db.execute(select(Memory))).scalar_one()
    assert (memory.domain, memory.kind, memory.source) == (
        "planning",
        "lesson",
        "journal_extracted",
    )
    assert memory.source_quote == "I focus better before lunch"
    assert memory.source_ref_id == source.id


async def test_a_lesson_from_an_email_creates_no_memory(db, sample_user):
    """AC15: nothing Jarvis reads (an email) proposes or saves a memory."""
    from app.domains.memory.models import Memory

    source = await _journal_source(db, sample_user.id, source_type="email")

    with pytest.raises(ValueError, match="journal"):
        await service.materialize_or_stage_extracted_item(
            db, sample_user.id, _lesson_item(), source.id
        )

    assert (await db.execute(select(Memory))).first() is None
    assert (await db.execute(select(Suggestion))).first() is None


async def test_count(client, seed_suggestions):
    headers, _, _, _, _ = seed_suggestions
    res = await client.get("/api/suggestions/count", headers=headers)
    assert res.status_code == 200
    assert res.json()["count"] == 2


async def test_dismiss(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s1.id}/dismiss", headers=headers)
    assert res.status_code == 200
    assert res.json()["dismissed"] is True
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 1


async def test_bulk_action(client, seed_suggestions):
    headers, _, s1, s2, _ = seed_suggestions
    res = await client.post(
        "/api/suggestions/bulk",
        headers=headers,
        json={
            "actions": [
                {"id": s1.id, "action": "dismiss"},
                {"id": s2.id, "action": "dismiss"},
            ]
        },
    )
    assert res.status_code == 200
    assert res.json()["processed"] == 2
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 0


async def test_update_body_text(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions

    reparse_json = json.dumps(
        {
            "type": "task",
            "body_text": "Call amma at 8pm instead",
            "parsed_data": {"priority": 3},
            "goal_id": None,
            "confidence": 0.9,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)):
        res = await client.patch(
            f"/api/suggestions/{s1.id}",
            headers=headers,
            json={"body_text": "Call amma at 8pm instead"},
        )

    assert res.status_code == 200
    assert res.json()["body_text"] == "Call amma at 8pm instead"


async def test_update_health_suggestion_rejects_free_text_reparse(client, auth_and_user, db):
    headers, user_id = auth_and_user
    suggestion = Suggestion(
        user_id=user_id,
        type="physical_health_issue",
        body_text="My legs were swollen",
        parsed_data={"domain": "physical", "issue_name": "Swollen legs"},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    reparse = json.dumps(
        {
            "type": "task",
            "body_text": "Create a task instead",
            "parsed_data": {"title": "Create a task instead"},
            "goal_id": None,
            "confidence": 0.9,
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse)):
        response = await client.patch(
            f"/api/suggestions/{suggestion.id}",
            headers=headers,
            json={"body_text": "Create a task instead"},
        )

    assert response.status_code == 422
    assert suggestion.type == "physical_health_issue"


async def test_suggestions_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register",
        json={
            "email": "u1@example.com",
            "password": "secret",  # pragma: allowlist secret
            "name": "U1",
        },  # pragma: allowlist secret
    )
    r2 = await client.post(
        "/api/auth/register",
        json={
            "email": "u2@example.com",
            "password": "secret",  # pragma: allowlist secret
            "name": "U2",
        },  # pragma: allowlist secret
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    u1_id = r1.json()["user"]["id"]

    db.add(
        Suggestion(
            user_id=u1_id, type="task", body_text="U1 task", parsed_data={}, status="pending"
        )
    )
    await db.flush()

    c1 = await client.get("/api/suggestions/count", headers=h1)
    c2 = await client.get("/api/suggestions/count", headers=h2)
    assert c1.json()["count"] == 1
    assert c2.json()["count"] == 0


async def test_approve_task_creates_task_record(client, seed_suggestions, db):
    headers, user_id, s1, _, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["approved"] is True
    assert res.json()["created_record"]["table"] == "tasks"
    assert res.json()["created_record"]["id"] is not None

    # Verify task actually created
    tasks = await client.get("/api/tasks?status=confirmed", headers=headers)
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["title"] == "Call amma at 9pm"


async def test_approve_workout_creates_fitness_record(client, seed_suggestions, db):
    headers, _, _, s2, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s2.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["created_record"]["table"] == "fitness"
    assert "fitness" in res.headers.get("x-data-effects", "").split(",")


async def test_approve_sets_status(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 1  # only s2 remaining


async def test_approve_with_goal_link(client, seed_suggestions, db):
    headers, user_id, s1, _, _ = seed_suggestions
    # Create a goal first
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Family", "category": "personal"},
    )
    goal_id = goal_res.json()["id"]
    # Update suggestion to have goal_id
    s1.goal_id = goal_id
    await db.flush()

    res = await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    assert res.status_code == 200

    tasks = await client.get("/api/tasks?status=confirmed", headers=headers)
    assert tasks.json()[0]["goal_id"] == goal_id


async def test_edit_triggers_reparse(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions

    reparse_json = json.dumps(
        {
            "type": "task",
            "body_text": "Call amma at 8pm, high priority, before Friday",
            "parsed_data": {"priority": 4, "due_date": "2026-05-02"},
            "goal_id": None,
            "confidence": 0.9,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)):
        res = await client.patch(
            f"/api/suggestions/{s1.id}",
            headers=headers,
            json={"body_text": "Call amma at 8pm, high priority, before Friday"},
        )

    assert res.status_code == 200
    assert res.json()["body_text"] == "Call amma at 8pm, high priority, before Friday"
    assert res.json()["parsed_data"]["priority"] == 4


async def test_approve_task_with_scheduled_date_creates_scheduled_task(client, db):
    """A task suggestion whose parsed_data has scheduled_date should materialize
    as a scheduled task (not confirmed/unscheduled)."""
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "sched@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]

    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Do a workout tomorrow",
        parsed_data={
            "title": "Do a workout",
            "priority": 3,
            "scheduled_date": "2026-05-09",
            "scheduled_time": None,
            "effort_level": "medium",
            "effort_category": "exercise",
            "ai_reasoning": "User said tomorrow",
        },
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["created_record"]["table"] == "tasks"

    tasks = await client.get("/api/tasks?status=scheduled", headers=headers)
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["scheduled_date"] == "2026-05-09"
    assert tasks.json()[0]["title"] == "Do a workout"
    assert tasks.json()[0]["effort_category"] == "exercise"


async def test_approve_task_without_scheduled_date_stays_confirmed(client, db):
    """A task suggestion with no scheduled_date should materialize as confirmed
    (unscheduled backlog)."""
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "noschd@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]

    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma", "priority": 3, "scheduled_date": None},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)
    assert res.status_code == 200

    tasks = await client.get("/api/tasks?status=confirmed", headers=headers)
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["scheduled_date"] is None


async def test_approve_completed_task_creates_done_task(client, db):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "completed-task@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Refill pickles",
        parsed_data={"title": "Refill pickles", "status": "done"},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)

    assert res.status_code == 200
    tasks = await client.get("/api/tasks?status=done", headers=headers)
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["title"] == "Refill pickles"
    assert tasks.json()[0]["completed_at"] is not None


@pytest.mark.asyncio
async def test_task_materializer_uses_the_create_seam(db, sample_user):
    """The task materializer routes through the tasks create dispatcher: the
    dispatcher owns the status default and the done-stamp, and the write still
    declares the ``tasks`` Effect."""
    from app.core.effects import begin_effects, drain_effects
    from app.domains.suggestions.service import _materialize_task

    confirmed = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Call amma",
        parsed_data={"title": "Call amma"},
        status="approved",
    )
    done = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Refill pickles",
        parsed_data={"title": "Refill pickles", "status": "done"},
        status="approved",
    )
    db.add_all([confirmed, done])
    await db.flush()

    begin_effects()
    confirmed_result = await _materialize_task(db, sample_user.id, confirmed)
    done_result = await _materialize_task(db, sample_user.id, done)
    effects = drain_effects()

    assert confirmed_result.record.status == "confirmed"
    assert confirmed_result.record.completed_at is None
    assert done_result.record.status == "done"
    assert done_result.record.completed_at is not None
    assert "tasks" in effects


async def test_create_suggestion_demotes_orphan_goal_progress_to_event(client, db, auth_and_user):
    from app.domains.suggestions.service import create_suggestion

    _, user_id = auth_and_user
    suggestion = await create_suggestion(
        db,
        user_id,
        {
            "type": "goal_progress",
            "body_text": "Made progress on something vague",
            "parsed_data": {},
            "goal_id": None,
            "confidence": 0.9,
        },
    )
    assert suggestion.type == "event"
    assert suggestion.parsed_data["event_type"] == "reflection"
    assert suggestion.parsed_data["category"] == "goal_progress"


@pytest.mark.asyncio
async def test_approve_orphan_goal_progress_does_not_500(client, db, auth_and_user):
    headers, user_id = auth_and_user
    orphan = Suggestion(
        user_id=user_id,
        type="goal_progress",
        body_text="Reflecting on goals broadly",
        parsed_data={},
        goal_id=None,
        status="pending",
    )
    db.add(orphan)
    await db.flush()

    res = await client.post(f"/api/suggestions/{orphan.id}/approve", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["approved"] is True


@pytest.mark.asyncio
async def test_approve_goal_progress_creates_progress_record(client, db):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "gp@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]

    goal_res = await client.post(
        "/api/goals", headers=headers, json={"name": "Build Jarvis", "category": "projects"}
    )
    goal_id = goal_res.json()["id"]

    suggestion = Suggestion(
        user_id=user_id,
        type="goal_progress",
        body_text="Made lovely progress on Jarvis today",
        parsed_data={"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
        goal_id=goal_id,
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["created_record"]["table"] == "goal_progress"

    progress = (
        (await db.execute(select(GoalProgress).where(GoalProgress.goal_id == goal_id)))
        .scalars()
        .all()
    )
    assert len(progress) == 1
    # A legacy suggestion still carrying a mood rating accepts; the note has none.
    assert not hasattr(progress[0], "sentiment")


@pytest.mark.asyncio
async def test_approve_goal_progress_uses_journal_date(client, db):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "gp-date@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]
    goal_res = await client.post(
        "/api/goals", headers=headers, json={"name": "Build Jarvis", "category": "projects"}
    )
    source = InputSource(
        user_id=user_id, type="journal", content="Yesterday", date=date(2026, 9, 2)
    )
    db.add(source)
    await db.flush()
    suggestion = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="goal_progress",
        body_text="Made progress",
        parsed_data={"note": "Made progress"},
        goal_id=goal_res.json()["id"],
    )
    db.add(suggestion)
    await db.flush()

    response = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)

    assert response.status_code == 200
    progress = (
        (
            await db.execute(
                select(GoalProgress).where(GoalProgress.goal_id == goal_res.json()["id"])
            )
        )
        .scalars()
        .all()
    )
    assert progress[0].date == date(2026, 9, 2)


@pytest.mark.asyncio
async def test_list_by_input_source_returns_all_statuses(client, db):
    from app.domains.suggestions.service import (
        create_suggestion,
        dismiss_suggestion,
        list_by_input_source,
    )

    # Register user
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "lbis1@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },  # pragma: allowlist secret
    )
    user_id = res.json()["user"]["id"]

    # One pending, one dismissed, one approved (simulate by setting status directly)
    s_pending = await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Pending task",
            "parsed_data": {},
        },
    )
    s_dismissed = await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Dismissed task",
            "parsed_data": {},
        },
    )
    await dismiss_suggestion(db, s_dismissed)

    s_approved = await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Approved task",
            "parsed_data": {},
        },
    )
    s_approved.status = "approved"
    await db.flush()

    # Different input_source — should NOT be returned
    await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": "src-2",
            "type": "task",
            "body_text": "Other source",
            "parsed_data": {},
        },
    )

    result = await list_by_input_source(db, user_id, "src-1")
    ids = {s.id for s in result}
    assert ids == {s_pending.id, s_dismissed.id, s_approved.id}


@pytest.mark.asyncio
async def test_list_by_input_source_user_scoped(client, db):
    from app.domains.suggestions.service import create_suggestion, list_by_input_source

    # Register two users
    res1 = await client.post(
        "/api/auth/register",
        json={
            "email": "lbis2a@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "User1",
        },  # pragma: allowlist secret
    )
    user1_id = res1.json()["user"]["id"]

    res2 = await client.post(
        "/api/auth/register",
        json={
            "email": "lbis2b@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "User2",
        },  # pragma: allowlist secret
    )
    user2_id = res2.json()["user"]["id"]

    await create_suggestion(
        db,
        user1_id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "User 1",
            "parsed_data": {},
        },
    )
    await create_suggestion(
        db,
        user2_id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "User 2",
            "parsed_data": {},
        },
    )

    result = await list_by_input_source(db, user1_id, "src-1")
    assert len(result) == 1
    assert result[0].body_text == "User 1"


@pytest.fixture
async def fitness_auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "fits@e.com", "password": "p", "name": "FS"},  # pragma: allowlist secret
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_approve_meal_writes_ingredients(client, fitness_auth_headers, db):
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="meal",
        body_text="paneer bhurji",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "paneer bhurji",
            "consumed_at_time": "13:30",
            "ingredients": [
                {
                    "raw_text": "200g paneer",
                    "name": "paneer",
                    "qty": 200,
                    "unit": "g",
                    "grams_equivalent": 200,
                    "kcal": 592,
                    "protein_g": 50,
                    "carbs_g": 7,
                    "fat_g": 42,
                    "fiber_g": 0,
                    "confidence": "high",
                    "source": "seed",
                },
            ],
            "is_cheat_meal": False,
        },
        status="pending",
    )
    db.add(sug)
    await db.flush()

    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["created_record"]["table"] == "nutrition"

    from sqlalchemy import func, select

    from app.domains.foods.models import MealIngredient

    count = (await db.execute(select(func.count()).select_from(MealIngredient))).scalar()
    assert count == 1


async def test_approve_weight_upserts(client, fitness_auth_headers, db):
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="weight",
        body_text="weight 72.4",
        parsed_data={"weight_kg": 72.4, "date": "2026-05-15"},
        status="pending",
    )
    db.add(sug)
    await db.flush()
    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200
    assert r.json()["created_record"]["table"] == "weight"


async def test_approve_fitness_milestone_creates_event(client, fitness_auth_headers, db):
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="fitness_milestone",
        body_text="first pull-up",
        parsed_data={"title": "first pull-up", "category": "strength"},
        status="pending",
    )
    db.add(sug)
    await db.flush()
    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200
    assert r.json()["created_record"]["table"] == "events"

    from sqlalchemy import select

    from app.domains.events.models import GenericEvent

    rows = (
        (
            await db.execute(
                select(GenericEvent).where(GenericEvent.event_type == "fitness_milestone")
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1


async def test_approve_workout_with_user_declared_kcal_skips_met(client, fitness_auth_headers, db):
    """Burnt 250 cal in yoga → log has kcal=250, met=None, source='user_declared'."""
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="workout",
        body_text="Burnt 250 cal in yoga",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "yoga",
            "calories_burned_user_declared": 250,
        },
        status="pending",
    )
    db.add(sug)
    await db.flush()

    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["created_record"]["table"] == "fitness"

    from sqlalchemy import select

    from app.domains.fitness.models import PhysicalFitnessLog

    rows = (
        (await db.execute(select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == me)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    log = rows[0]
    assert log.calories_burned == 250
    assert log.met_value is None
    assert log.calorie_source == "user_declared"
    assert log.exercise_name == "yoga"
    assert log.duration_minutes is None


async def test_approve_workout_falls_back_to_met_when_no_user_kcal(
    client, fitness_auth_headers, db
):
    """Regression guard: existing MET path still works when no user-declared kcal."""
    me = (await client.get("/api/profile", headers=fitness_auth_headers)).json()["user_id"]
    sug = Suggestion(
        user_id=me,
        type="workout",
        body_text="30 min running",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
        status="pending",
    )
    db.add(sug)
    await db.flush()

    r = await client.post(f"/api/suggestions/{sug.id}/approve", headers=fitness_auth_headers)
    assert r.status_code == 200, r.text

    from sqlalchemy import select

    from app.domains.fitness.models import PhysicalFitnessLog

    log = (
        await db.execute(select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == me))
    ).scalar_one()
    # Without weight set, calories_burned will be None (no_weight reason).
    # Key assertion: calorie_source is NOT 'user_declared' — i.e., we took the MET branch.
    assert log.calorie_source != "user_declared"


# ── Retired mood / mental types (#550) ─────────────────────────────


@pytest.mark.asyncio
async def test_old_pending_mood_and_mental_suggestions_are_hidden(client, db, auth_and_user):
    """Mood logging is gone; an old pending row must not break or appear in the bell."""
    headers, user_id = auth_and_user
    for sug_type in ("mood", "mental"):
        db.add(
            Suggestion(
                user_id=user_id,
                type=sug_type,
                body_text="Feeling great today",
                parsed_data={"mood_score": 8},
                status="pending",
            )
        )
    db.add(
        Suggestion(
            user_id=user_id,
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            status="pending",
        )
    )
    await db.flush()

    r = await client.get("/api/suggestions", headers=headers)
    assert r.status_code == 200, r.text
    assert [item["type"] for item in r.json()] == ["task"]
    assert await service.count_pending(db, user_id) == 1


def test_mood_and_mental_have_no_materializer():
    assert "mood" not in service.REGISTRY
    assert "mental" not in service.REGISTRY


# ---- Declared effects ----


async def test_dismiss_declares_suggestions_effect(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s1.id}/dismiss", headers=headers)
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "").split(",")
    assert "suggestions" in effects


@pytest.mark.asyncio
async def test_task_suggestion_with_repeat_creates_the_recurring_task(db, sample_user):
    """Approving a repeat-carrying task suggestion creates the real recurring task.

    The review Pane's field edit and the chat edit write ``parsed_data.repeat``;
    approving it rides the one task-creation path, so today's occurrence row is
    written with the internal series anchor (#rail-native review)."""
    from app.core.time import today as user_today
    from app.domains.suggestions.service import approve_suggestion
    from app.domains.tasks.models import TaskSeries
    from app.domains.tasks.service import list_tasks

    on = await user_today(db, sample_user.id)
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Spend 1 hour on up-skilling",
        parsed_data={"title": "Up-skill", "repeat": {"freq": "daily"}},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    payload = await approve_suggestion(db, suggestion)

    tasks = await list_tasks(db, sample_user.id)
    assert [task.title for task in tasks] == ["Up-skill"]
    assert tasks[0].series_id is not None
    assert tasks[0].scheduled_date == on
    series = list(
        (await db.execute(select(TaskSeries).where(TaskSeries.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(series) == 1
    assert series[0].freq == "daily"
    assert series[0].start_date == on
    assert payload["table"] == "tasks"
    assert payload["id"] == tasks[0].id
    assert suggestion.status == "approved"


@pytest.mark.asyncio
async def test_task_suggestion_with_a_future_start_repeat_reports_the_series(db, sample_user):
    """A repeat whose first occurrence is later creates no row yet.

    The materializer must not read a task id that does not exist; it reports the
    series identity (and its repeat label/first date) so approve says what
    happened instead of claiming a task was created."""
    from app.core.time import today as user_today
    from app.domains.suggestions.service import approve_suggestion
    from app.domains.tasks.models import TaskSeries
    from app.domains.tasks.service import list_tasks

    on = await user_today(db, sample_user.id)
    # Always a later day (next month when today is the 28th-31st).
    month_day = on.day % 28 + 1
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Pay rent on the 1st",
        parsed_data={
            "title": "Pay rent",
            "repeat": {"freq": "monthly", "month_day": month_day},
        },
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    payload = await approve_suggestion(db, suggestion)

    tasks = await list_tasks(db, sample_user.id)
    assert tasks == []
    series = list(
        (await db.execute(select(TaskSeries).where(TaskSeries.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(series) == 1
    assert payload["table"] == "tasks"
    # No row was created, so the historical ``id`` contract stays None and the
    # created series identity rides additively.
    assert payload["id"] is None
    assert payload["series_id"] == series[0].id
    assert payload["first_occurrence_date"] == series[0].start_date.isoformat()
    assert payload["repeat_label"].startswith("Monthly on the ")
    assert suggestion.status == "approved"


@pytest.mark.asyncio
async def test_unapproved_task_materialization_still_ignores_a_stray_repeat(db, sample_user):
    """Extraction auto-materialization ignores parsed_data.repeat as before (#248).

    Only the user's approval may act on a rule written by the review surface; an
    unapproved extracted item that somehow carries one stays a one-off task, so a
    model guess can never silently create a series."""
    from app.domains.suggestions.service import _materialize_task
    from app.domains.tasks.models import TaskSeries

    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Pay rent",
        parsed_data={"title": "Pay rent", "repeat": {"freq": "daily"}},
        status="approved",  # staged row shape; the materializer is asked unapproved
    )
    db.add(suggestion)
    await db.flush()

    result = await _materialize_task(db, sample_user.id, suggestion)

    assert result.record is not None
    assert result.record.series_id is None
    series = list(
        (await db.execute(select(TaskSeries).where(TaskSeries.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert series == []


async def test_approving_a_quota_repeat_creates_the_quota_and_no_row(client, db, auth_and_user):
    """A quota cadence derives no dates: approving it creates the anchor only."""
    headers, user_id = auth_and_user
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Run three times a week",
        parsed_data={
            "title": "Run",
            "repeat": {"cadence": "quota", "period": "week", "target_count": 3},
        },
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)

    assert res.status_code == 200, res.text
    created = res.json()["created_record"]
    assert created["table"] == "tasks"
    assert created["id"] is None
    assert created["series_id"]
    assert created["repeat_label"] == "3 times a week"
    assert created["target_count"] == 3
    assert created["period_start"] and created["period_end"]
    assert [task.title for task in await _tasks_for(db, user_id)] == []


async def test_approving_a_task_suggestion_with_an_invalid_repeat_is_a_400(
    client, db, auth_and_user
):
    """The Capability/Pane validate rules on write; approve is the safety net."""
    headers, user_id = auth_and_user
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Pay rent monthly",
        parsed_data={
            "title": "Pay rent",
            # A daily rule cannot carry a weekday mask.
            "repeat": {"freq": "daily", "weekdays": [0]},
        },
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)

    assert res.status_code == 400
    await db.refresh(suggestion)
    assert suggestion.status == "pending"
    assert [task.title for task in await _tasks_for(db, user_id)] == []


async def _tasks_for(db, user_id: str):
    from app.domains.tasks.service import list_tasks

    return await list_tasks(db, user_id)


# ---- Rail-native review: the Pane's direct field edit ----------------


async def test_field_edit_updates_the_staged_task_and_declares_its_effect(
    client, db, auth_and_user
):
    headers, user_id = auth_and_user
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Spend 1 hour on up-skilling",
        parsed_data={"title": "Up-skill"},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.patch(
        f"/api/suggestions/{suggestion.id}/fields",
        headers=headers,
        json={
            "title": "Up-skill for 1 hour",
            "priority": 2,
            "due_date": "2026-11-02",
            "scheduled_date": "2026-11-01",
            "scheduled_time": "07:30",
            "estimated_minutes": 60,
            "effort_level": "medium",
            "effort_category": "creative",
            "repeat": {"freq": "weekly", "weekdays": [0, 2]},
        },
    )

    assert res.status_code == 200, res.text
    parsed = res.json()["parsed_data"]
    assert parsed["title"] == "Up-skill for 1 hour"
    assert parsed["priority"] == 2
    assert parsed["due_date"] == "2026-11-02"
    assert parsed["scheduled_date"] == "2026-11-01"
    assert parsed["scheduled_time"] == "07:30"
    assert parsed["estimated_minutes"] == 60
    assert parsed["effort_level"] == "medium"
    assert parsed["effort_category"] == "creative"
    assert parsed["repeat"]["freq"] == "weekly"
    assert parsed["repeat"]["interval"] == 1  # defaults explicit, never a partial guess
    assert parsed["repeat"]["weekdays"] == [0, 2]
    assert parsed["repeat_label"] == "Mon, Wed"  # server wording authority
    assert "suggestions" in res.headers.get("x-data-effects", "").split(",")
    assert res.json()["type"] == "task"


async def test_field_edit_null_clears_repeat_and_omitted_fields_are_untouched(
    client, db, auth_and_user
):
    headers, user_id = auth_and_user
    repeat = {"cadence": "date_set", "freq": "daily", "interval": 1, "weekdays": None}
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Up-skill",
        parsed_data={
            "title": "Up-skill",
            "priority": 2,
            "repeat": repeat,
            "repeat_label": "Daily",
        },
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.patch(
        f"/api/suggestions/{suggestion.id}/fields", headers=headers, json={"repeat": None}
    )

    assert res.status_code == 200, res.text
    assert res.json()["parsed_data"] == {"title": "Up-skill", "priority": 2}


async def test_field_edit_rejects_non_task_and_resolved_suggestions(client, db, auth_and_user):
    headers, user_id = auth_and_user
    workout = Suggestion(
        user_id=user_id,
        type="workout",
        body_text="Ran 5k",
        parsed_data={"log_type": "workout"},
        status="pending",
    )
    resolved = Suggestion(
        user_id=user_id, type="task", body_text="Done", parsed_data={}, status="dismissed"
    )
    db.add_all([workout, resolved])
    await db.flush()

    not_editable = await client.patch(
        f"/api/suggestions/{workout.id}/fields", headers=headers, json={"title": "Nope"}
    )
    assert not_editable.status_code == 422
    assert not_editable.json()["error"] == "not_editable"

    already = await client.patch(
        f"/api/suggestions/{resolved.id}/fields", headers=headers, json={"title": "Nope"}
    )
    assert already.status_code == 409
    assert already.json()["error"] == "already_resolved"


async def test_field_edit_rejects_an_invalid_repeat_without_writing(client, db, auth_and_user):
    headers, user_id = auth_and_user
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Pay rent",
        parsed_data={"title": "Pay rent"},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.patch(
        f"/api/suggestions/{suggestion.id}/fields",
        headers=headers,
        json={"repeat": {"freq": "daily", "weekdays": [0]}},
    )

    assert res.status_code == 422
    assert res.json()["error"] == "invalid_fields"
    await db.refresh(suggestion)
    assert suggestion.parsed_data == {"title": "Pay rent"}


async def test_field_edit_is_owner_scoped(client, auth_and_user):
    headers, _ = auth_and_user
    missing = await client.patch(
        "/api/suggestions/does-not-exist/fields", headers=headers, json={"title": "Nope"}
    )
    assert missing.status_code == 404


# --- statement_unlock (#543) --------------------------------------------------


def _unlock_item(user_id: str) -> Suggestion:
    return Suggestion(
        user_id=user_id,
        type="statement_unlock",
        body_text="Your date of birth: your SBI Card statement opens with it",
        parsed_data={
            "need": "fact",
            "key": "date_of_birth:",
            "field": "date_of_birth",
            "scope": None,
            "label": "Your date of birth",
            "statements": [],
            "still_locked": False,
            "resolved_by": None,
        },
    )


async def test_a_statement_unlock_item_ranks_with_money_account_questions(db, sample_user):
    from app.domains.suggestions import coaching

    item = _unlock_item(sample_user.id)
    assert coaching.suggestion_bell_rank(item) == 4
    assert coaching.is_opened_not_approved("statement_unlock")


async def test_a_statement_unlock_item_is_answered_never_approved(client, auth_and_user, db):
    headers, user_id = auth_and_user
    item = _unlock_item(user_id)
    db.add(item)
    await db.commit()

    approved = await client.post(f"/api/suggestions/{item.id}/approve", headers=headers)
    assert approved.status_code == 409
    assert approved.json()["error"] == "opened_not_approved"
    await db.refresh(item)
    assert item.status == "pending"


async def test_a_retired_statement_password_item_is_hidden_from_the_bell(client, auth_and_user, db):
    headers, user_id = auth_and_user
    db.add(
        Suggestion(
            user_id=user_id,
            type="finance_statement_password",  # pragma: allowlist secret
            body_text="Statement password needed: HDFC Regalia",
            parsed_data={"account_id": "acc-1"},
        )
    )
    db.add(_unlock_item(user_id))
    await db.commit()

    listed = (await client.get("/api/suggestions", headers=headers)).json()
    assert [item["type"] for item in listed] == ["statement_unlock"]
