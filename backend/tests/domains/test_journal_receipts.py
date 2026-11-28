"""Extraction receipts: history stays readable and undoable (#308, #549).

Since #549 the Assistant reads the journal and nothing writes a new receipt.
Receipts already on file still show as ``auto_added`` on the journal read and
undo through the owning domain services — honestly, so work the user has since
completed or edited is kept. These tests seed legacy receipts directly (the
writer is gone) and pin the read, the undo, the ownership boundary, idempotency
and that a journal read writes no receipt.
"""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.journal_reader import JournalReadResult
from app.ai.schemas import ExtractedItem
from app.core.models import User
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.goals.models import Goal, GoalProgress
from app.domains.journal.models import ExtractionReceipt
from app.domains.journal.service import get_entry, trigger_extraction
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.suggestions.service import materialize_or_stage_extracted_item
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


async def _seed_legacy_receipt(db, user_id: str, entry, items: list[ExtractedItem]):
    """Materialize ``items`` and file the receipt the retired extraction run wrote."""
    receipt_items = []
    for item in items:
        outcome = await materialize_or_stage_extracted_item(db, user_id, item, entry.id)
        assert outcome.record is not None
        receipt_items.append(
            {
                "entity_type": item.type,
                "entity_id": outcome.record.id,
                "label": item.body_text,
            }
        )
    receipt = ExtractionReceipt(
        user_id=user_id,
        source="journal",
        input_source_id=entry.id,
        items=receipt_items,
        suggestion_count=0,
        created_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(receipt)
    await db.commit()
    return receipt


async def _receipts(db) -> list[ExtractionReceipt]:
    return list((await db.scalars(select(ExtractionReceipt))).all())


async def test_a_journal_read_writes_no_receipt(client, auth_headers, db):
    await client.put(
        "/api/journal/2026-05-04", headers=auth_headers, json={"text": "Ran 5k before lunch."}
    )
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 4))
    reader = AsyncMock(return_value=JournalReadResult(made_call=True, notes_created=["n1"]))

    with patch("app.ai.journal_reader.read_entry", reader):
        await trigger_extraction(db, user_id, entry, today=date(2026, 5, 4))
    await db.commit()

    reader.assert_awaited_once()
    assert await _receipts(db) == []
    res = await client.get("/api/journal/2026-05-04", headers=auth_headers)
    assert res.json()["auto_added"] is None


async def test_a_legacy_receipt_still_reads_as_auto_added(client, auth_headers, db):
    save = await client.put(
        "/api/journal/2026-05-05", headers=auth_headers, json={"text": "Amma call and plumber."}
    )
    user_id = await _user_id(db)
    entry = await get_entry(db, user_id, date(2026, 5, 5))
    receipt = await _seed_legacy_receipt(
        db,
        user_id,
        entry,
        [
            ExtractedItem(
                type="task",
                body_text="Call amma",
                parsed_data={"title": "Call amma"},
                confidence=0.9,
            )
        ],
    )

    res = await client.get("/api/journal/2026-05-05", headers=auth_headers)
    assert res.json()["input_source_id"] == save.json()["input_source_id"]
    auto_added = res.json()["auto_added"]
    assert auto_added["receipt_id"] == receipt.id
    assert auto_added["count"] == 1
    assert auto_added["items"][0]["label"] == "Call amma"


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
    entry = await get_entry(db, user_id, date(2026, 5, 8))
    with patch("app.ai.food_lookup.FoodLookup.resolve", unresolved_lookup):
        receipt = await _seed_legacy_receipt(db, user_id, entry, items)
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
    assert res.json()["extraction_status"] == "pending"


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
    receipt = await _seed_legacy_receipt(db, user_id, entry, items)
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
    receipt = await _seed_legacy_receipt(db, user_id, entry, items)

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
    receipt = await _seed_legacy_receipt(db, user_id, entry, items)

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
