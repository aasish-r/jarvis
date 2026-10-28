"""Extraction receipts for journal auto-writes (#308, T8).

Covers the whole loop: an extraction run that materializes records writes exactly
one owned receipt (and counts, never lists, the suggestions it staged), the
journal read exposes the active receipt as ``auto_added``, and undo reverses the
created rows through the owning domain services — honestly, so work the user has
since completed or edited is kept rather than force-deleted. Also pins the
ownership boundary (another user cannot see or undo a receipt) and idempotency.
"""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.core.models import User
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.goals.models import Goal, GoalProgress
from app.domains.journal.dedupe import DedupeDecision
from app.domains.journal.models import ExtractionReceipt
from app.domains.journal.service import get_entry, trigger_extraction
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "receipts@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "R",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _user_id(db, email="receipts@example.com") -> str:
    return await db.scalar(select(User.id).where(User.email == email))


def _all_new_items(items):
    return patch(
        "app.domains.journal.service.dedupe_extracted_items",
        Mock(return_value=[DedupeDecision(new_index=i) for i in range(len(items))]),
    )


def _engine_returns(items):
    return patch(
        "app.domains.journal.service.extract_items",
        AsyncMock(return_value=FullExtractionResult(items=items)),
    )


async def _receipts(db) -> list[ExtractionReceipt]:
    return list((await db.scalars(select(ExtractionReceipt))).all())


async def test_live_extraction_writes_one_receipt_and_read_payload(client, auth_headers, db):
    save = await client.put(
        "/api/journal/2026-05-04", headers=auth_headers, json={"text": "Amma call and plumber."}
    )
    entry_id = save.json()["input_source_id"]
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 4))
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma", "priority": 3},
            confidence=0.9,
        ),
        ExtractedItem(
            type="task",
            body_text="Book the plumber",
            parsed_data={"title": "Book the plumber"},
            confidence=0.9,
        ),
    ]

    with _engine_returns(items), _all_new_items(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()

    receipts = await _receipts(db)
    assert len(receipts) == 1
    receipt = receipts[0]
    assert receipt.source == "journal"
    assert receipt.input_source_id == entry_id
    assert receipt.user_id == user_id
    assert receipt.undone_at is None
    assert receipt.suggestion_count == 0
    assert [item["entity_type"] for item in receipt.items] == ["task", "task"]
    assert {item["label"] for item in receipt.items} == {"Call amma", "Book the plumber"}
    assert all(item["entity_id"] for item in receipt.items)

    res = await client.get("/api/journal/2026-05-04", headers=auth_headers)
    auto_added = res.json()["auto_added"]
    assert auto_added["receipt_id"] == receipt.id
    assert auto_added["count"] == 2
    assert auto_added["suggestion_count"] == 0
    assert {item["label"] for item in auto_added["items"]} == {
        "Call amma",
        "Book the plumber",
    }


async def test_receipt_counts_staged_suggestions_without_listing_them(client, auth_headers, db):
    await client.put(
        "/api/journal/2026-05-05", headers=auth_headers, json={"text": "Call amma. Maybe yoga."}
    )
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 5))
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="task",
            body_text="Maybe yoga",
            parsed_data={"title": "Maybe yoga"},
            confidence=0.69,
        ),
    ]

    with _engine_returns(items), _all_new_items(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()

    receipt = (await _receipts(db))[0]
    assert len(receipt.items) == 1
    assert receipt.items[0]["label"] == "Call amma"
    assert receipt.suggestion_count == 1

    pending = list((await db.scalars(select(Suggestion))).all())
    assert [s.body_text for s in pending] == ["Maybe yoga"]

    # Undoing the record never resolves the bell on the user's behalf.
    res = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=auth_headers)
    assert res.status_code == 200
    pending = list((await db.scalars(select(Suggestion))).all())
    assert [s.body_text for s in pending] == ["Maybe yoga"]
    assert pending[0].status == "pending"


async def test_no_receipt_when_the_run_creates_nothing(client, auth_headers, db):
    await client.put("/api/journal/2026-05-06", headers=auth_headers, json={"text": "Maybe yoga."})
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 6))
    items = [
        ExtractedItem(
            type="task",
            body_text="Maybe yoga",
            parsed_data={"title": "Maybe yoga"},
            confidence=0.5,
        )
    ]

    with _engine_returns(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()

    assert await _receipts(db) == []
    res = await client.get("/api/journal/2026-05-06", headers=auth_headers)
    assert res.json()["auto_added"] is None


async def test_receipt_does_not_claim_a_preexisting_manual_weight(client, auth_headers, db):
    """A materializer that hands back a manual same-day row created nothing."""
    user_id = await _user_id(db)
    manual = WeightLog(
        user_id=user_id,
        date=date(2026, 5, 7),
        weight_kg=80,
        source_id=None,
        status="confirmed",
    )
    db.add(manual)
    await db.flush()
    await client.put(
        "/api/journal/2026-05-07", headers=auth_headers, json={"text": "Weight was 75kg."}
    )
    entry = await get_entry(db, user_id, date(2026, 5, 7))
    items = [
        ExtractedItem(
            type="weight",
            body_text="Weight was 75kg",
            parsed_data={"weight_kg": 75.0},
            confidence=0.9,
        )
    ]

    with _engine_returns(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()

    assert await _receipts(db) == []
    assert (await client.get("/api/journal/2026-05-07", headers=auth_headers)).json()[
        "auto_added"
    ] is None


async def test_undo_removes_every_materializer_type(client, auth_headers, db):
    """One receipt, one undo, every materializer kind the extractor can create."""
    user_id = await _user_id(db)
    goal = Goal(
        user_id=user_id,
        name="Run a 10k",
        description="",
        why="",
        category="fitness",
    )
    db.add(goal)
    await db.flush()
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "A day with one of everything."},
    )
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="workout",
            body_text="Went for a run",
            parsed_data={
                "log_type": "workout",
                "exercise_name": "Run",
                "duration_minutes": 30,
            },
            confidence=0.9,
        ),
        ExtractedItem(
            type="meal",
            body_text="Dal and rice for lunch",
            parsed_data={
                "meal_type": "lunch",
                "description": "Dal and rice",
                "ingredients": [
                    {
                        "name": "dal",
                        "qty": 1,
                        "unit": "bowl",
                        "kcal_user_declared": 300,
                    }
                ],
            },
            confidence=0.9,
        ),
        ExtractedItem(
            type="weight",
            body_text="Weight was 75kg",
            parsed_data={"weight_kg": 75.0},
            confidence=0.9,
        ),
        ExtractedItem(
            type="sleep",
            body_text="Slept 8 hours",
            parsed_data={"bed_time": "22:30", "wake_time": "06:30"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="mental",
            body_text="Felt calm",
            parsed_data={"session_type": "mood", "mood_score": 4},
            confidence=0.9,
        ),
        ExtractedItem(
            type="event",
            body_text="Dinner with friends",
            parsed_data={"event_type": "social"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="goal_progress",
            body_text="Ran 5k towards the 10k goal",
            parsed_data={"note": "Ran 5k", "sentiment": 4},
            goal_id=goal.id,
            confidence=0.9,
        ),
    ]

    unresolved_lookup = AsyncMock(
        return_value=SimpleNamespace(food_item=None, issue=None, confidence="high", source="user")
    )
    with (
        _engine_returns(items),
        _all_new_items(items),
        patch("app.ai.food_lookup.FoodLookup.resolve", unresolved_lookup),
    ):
        res = await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)
    assert res.status_code == 200

    receipt = (await _receipts(db))[0]
    assert {item["entity_type"] for item in receipt.items} == {
        "task",
        "workout",
        "meal",
        "weight",
        "sleep",
        "mental",
        "event",
        "goal_progress",
    }
    assert len(receipt.items) == 8

    undo = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=auth_headers)
    assert undo.status_code == 200
    body = undo.json()
    assert body["status"] == "undone"
    assert body["removed"] == 8
    assert body["kept"] == 0
    assert body["failed"] == 0

    for model in (
        PhysicalFitnessLog,
        NutritionLog,
        WeightLog,
        SleepLog,
        MentalFitnessLog,
        GoalProgress,
    ):
        assert list((await db.scalars(select(model))).all()) == [], model.__name__
    tasks = list((await db.scalars(select(Task))).all())
    assert [task.deleted_at is not None for task in tasks] == [True]

    # The receipt is gone from the read; the entry itself is untouched.
    res = await client.get("/api/journal/2026-05-08", headers=auth_headers)
    assert res.json()["auto_added"] is None
    assert res.json()["extraction_status"] == "extracted"


async def test_undo_keeps_completed_and_edited_work(client, auth_headers, db):
    """Partial undo: a completed task and an edited log are the user's, not ours."""
    await client.put(
        "/api/journal/2026-05-09",
        headers=auth_headers,
        json={"text": "Call amma. Ate dal. Weight 75."},
    )
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 9))
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="task",
            body_text="Book the plumber",
            parsed_data={"title": "Book the plumber"},
            confidence=0.9,
        ),
        ExtractedItem(
            type="weight",
            body_text="Weight was 75kg",
            parsed_data={"weight_kg": 75.0},
            confidence=0.9,
        ),
    ]
    with _engine_returns(items), _all_new_items(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()

    receipt = (await _receipts(db))[0]
    tasks = {task.title: task for task in (await db.scalars(select(Task))).all()}
    tasks["Call amma"].status = "done"
    tasks["Call amma"].completed_at = datetime.now(UTC)
    weight = await db.scalar(select(WeightLog))
    # The user corrected the measurement after extraction: its own timestamps
    # are the edit signal the undo respects.
    weight.updated_at = weight.created_at + timedelta(minutes=5)
    await db.flush()

    undo = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=auth_headers)
    assert undo.status_code == 200
    body = undo.json()
    assert body["status"] == "undone"
    assert body["removed"] == 1
    assert body["kept"] == 2
    assert body["failed"] == 0
    kept = {item["entity_type"]: item for item in body["items"] if item["status"] == "kept"}
    assert kept["task"]["detail"] == "completed"
    assert kept["weight"]["detail"] == "edited since"

    # The user's work survives; the untouched task is gone.
    assert tasks["Call amma"].deleted_at is None
    assert tasks["Book the plumber"].deleted_at is not None
    assert await db.scalar(select(WeightLog)) is not None

    # The receipt itself reads as undone afterwards (the verdict was delivered).
    res = await client.get("/api/journal/2026-05-09", headers=auth_headers)
    assert res.json()["auto_added"] is None


async def test_undo_is_idempotent(client, auth_headers, db):
    await client.put("/api/journal/2026-05-10", headers=auth_headers, json={"text": "Call amma."})
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 10))
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.9,
        )
    ]
    with _engine_returns(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()
    receipt = (await _receipts(db))[0]

    first = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=auth_headers)
    assert first.json()["status"] == "undone"
    assert first.json()["removed"] == 1

    second = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=auth_headers)
    assert second.status_code == 200
    assert second.json()["status"] == "already_undone"
    assert second.json()["removed"] == 0
    assert second.json()["items"] == []


async def test_receipt_is_owner_scoped(client, auth_headers, db):
    await client.put("/api/journal/2026-05-11", headers=auth_headers, json={"text": "Call amma."})
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 11))
    items = [
        ExtractedItem(
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
            confidence=0.9,
        )
    ]
    with _engine_returns(items):
        await trigger_extraction(db, user_id, entry)
    await db.commit()
    receipt = (await _receipts(db))[0]

    other = await client.post(
        "/api/auth/register",
        json={
            "email": "other@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "O",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    await client.put(
        "/api/journal/2026-05-11", headers=other_headers, json={"text": "Somebody else."}
    )

    # The other user's read of the same date never shows the receipt…
    read = await client.get("/api/journal/2026-05-11", headers=other_headers)
    assert read.status_code == 200
    assert read.json()["auto_added"] is None

    # …and their undo of it is a 404, not a 403 (no existence oracle).
    undo = await client.post(f"/api/journal/receipts/{receipt.id}/undo", headers=other_headers)
    assert undo.status_code == 404
    refreshed = await db.scalar(select(ExtractionReceipt).where(ExtractionReceipt.id == receipt.id))
    assert refreshed.undone_at is None
    task = await db.scalar(select(Task))
    assert task is not None and task.deleted_at is None
