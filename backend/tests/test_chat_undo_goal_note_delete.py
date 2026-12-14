"""Chat Undo for goal and note deletes (#580): soft deletes are undoable from the card."""

from datetime import date

import pytest

from app.ai import trust
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.goals import DeleteGoalInput
from app.core.auth.service import create_token
from app.domains.conversation.service import get_or_create_active
from app.domains.goals import service as goals_service
from app.domains.notes import service as notes_service
from app.domains.tasks.models import TaskSeries

pytestmark = pytest.mark.asyncio


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _delete_through_card(client, db, user, capability_name, params):
    registry = build_default_registry()
    capability = registry.get(capability_name)
    conversation = await get_or_create_active(db, user.id)
    outcome = await trust.execute(
        db,
        user_id=user.id,
        conversation_id=conversation.id,
        capability=capability,
        params=capability.input_schema.model_validate(params),
    )
    assert outcome.outcome is trust.TrustOutcome.staged
    assert "cannot be undone" not in outcome.pending.summary
    approved = await client.post(
        f"/api/conversation/pending-actions/{outcome.pending.id}/approve",
        headers=_headers(user.id),
    )
    assert approved.status_code == 200
    thread = (await client.get("/api/conversation", headers=_headers(user.id))).json()
    action_id = next(a["id"] for m in thread["messages"] for a in m["actions"])
    return outcome.pending.summary, action_id


async def test_goal_delete_card_undo_restores_goal_and_habits(client, db, sample_user):
    goal = await goals_service.create_goal(
        db, sample_user.id, {"category": "general", "name": "Run more"}
    )
    series = TaskSeries(
        user_id=sample_user.id,
        title="Run",
        freq="daily",
        interval=1,
        start_date=date.today(),
        goal_id=goal.id,
    )
    db.add(series)
    await db.flush()

    summary, action_id = await _delete_through_card(
        client, db, sample_user, "goals.delete", {"goal_id": goal.id}
    )
    assert "habit" in summary and "undo" in summary
    assert await goals_service.get_goal(db, sample_user.id, goal.id) is None

    undone = await client.post(
        f"/api/conversation/actions/{action_id}/undo", headers=_headers(sample_user.id)
    )
    assert undone.status_code == 200
    restored = await goals_service.get_goal(db, sample_user.id, goal.id)
    assert restored is not None and restored.deleted_at is None
    await db.refresh(series)
    assert series.goal_id == goal.id  # still linked: the habits come back with the goal


async def test_goal_delete_preview_without_habits_offers_undo(db, sample_user):
    goal = await goals_service.create_goal(
        db, sample_user.id, {"category": "general", "name": "Read"}
    )
    capability = build_default_registry().get("goals.delete")
    preview = await capability.preview(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        DeleteGoalInput(goal_id=goal.id),
    )
    assert "cannot be undone" not in preview.summary
    assert "undo" in preview.summary


async def test_note_delete_preview_names_the_note_and_offers_undo(db, sample_user):
    from app.ai.capabilities.notes import DeleteNoteInput

    note_list = await notes_service.create_note_list(db, sample_user.id, "Ideas")
    note = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Keep me", "body": "x"}
    )
    preview = (
        await build_default_registry()
        .get("notes.delete")
        .preview(
            CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
            DeleteNoteInput(note_id=note.id),
        )
    )
    assert preview.summary == "Delete 'Keep me'? You can undo this."


async def test_note_delete_card_undo_restores_note(client, db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Ideas")
    note = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Keep me", "body": "x"}
    )
    _, action_id = await _delete_through_card(
        client, db, sample_user, "notes.delete", {"note_id": note.id}
    )
    assert await notes_service.get_note(db, sample_user.id, note.id) is None

    undone = await client.post(
        f"/api/conversation/actions/{action_id}/undo", headers=_headers(sample_user.id)
    )
    assert undone.status_code == 200
    assert await notes_service.get_note(db, sample_user.id, note.id) is not None


async def test_restore_capabilities_are_hidden_and_descriptions_are_honest():
    registry = build_default_registry()
    assert registry.get("goals.restore_deleted").hidden
    assert registry.get("notes.restore_deleted").hidden
    for name in ("goals.delete", "notes.delete"):
        assert "cannot be undone" not in registry.get(name).description
