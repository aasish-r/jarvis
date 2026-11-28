"""Approving or rejecting a journal-staged action is quiet (#549 T6, ADR-0059 §6).

A destructive write the journal staged lives in the day's hidden journal thread.
The Journal margin answers it through the Conversation's own
``/api/conversation/pending-actions/{id}/approve|reject`` routes; doing so must
apply (or drop) the action and post nothing into the user's Conversation. A
pending action staged by a Conversation turn keeps its "Done — …" reply.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.models import User
from app.domains.assistant_actions import service as actions_service
from app.domains.assistant_actions.models import AssistantAction
from app.domains.conversation.models import Conversation, Message
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.journal import service as journal_service
from app.domains.journal.models import JournalNote
from app.domains.tasks.models import Task

DAY = date(2026, 11, 20)


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "quiet@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Q",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _user_id(db) -> str:
    return await db.scalar(select(User.id).where(User.email == "quiet@example.com"))


async def _message_count(db) -> int:
    return await db.scalar(select(func.count()).select_from(Message))


async def _staged_delete(client, auth_headers, db) -> tuple[str, str, str]:
    """A journal note whose tapped choice staged ``tasks.delete``: (note, pending, task)."""
    await client.put(
        f"/api/journal/{DAY}", headers=auth_headers, json={"text": "Dropped the gym task."}
    )
    user_id = await _user_id(db)
    entry = await journal_service.get_entry(db, user_id, DAY)
    made = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Gym", "priority": 3}
    )
    task_id = made.json()["id"]
    note = JournalNote(
        user_id=user_id,
        entry_date=DAY,
        input_source_id=entry.id,
        source_line="Dropped the gym task.",
        state="needs_ok",
        label="Delete the gym task?",
        choices=[
            {
                "id": "delete",
                "label": "Delete it",
                "capability": "tasks.delete",
                "params": {"task_id": task_id},
            }
        ],
    )
    db.add(note)
    await db.commit()
    staged = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "delete"}
    )
    assert staged.status_code == 200
    return note.id, staged.json()["pending_action_id"], task_id


async def _active_conversation_with_history(db) -> Conversation:
    conversation = await get_or_create_active(db, await _user_id(db))
    await append_message(db, conversation.id, "user", "What's on today?")
    await db.commit()
    return conversation


async def _active_conversations(db) -> list[Conversation]:
    return list(
        (await db.scalars(select(Conversation).where(Conversation.status == "active"))).all()
    )


async def test_approving_a_journal_staged_action_applies_it_and_posts_nothing(
    client, auth_headers, db
):
    note_id, pending_id, task_id = await _staged_delete(client, auth_headers, db)
    conversation = await _active_conversation_with_history(db)
    before = await _message_count(db)

    res = await client.post(
        f"/api/conversation/pending-actions/{pending_id}/approve", headers=auth_headers
    )

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "approved" and body["message_id"] is None
    task = await db.get(Task, task_id)
    await db.refresh(task)
    assert task.deleted_at is not None
    assert await _message_count(db) == before
    assert [c.id for c in await _active_conversations(db)] == [conversation.id]
    # The applied write is still recorded (so it stays undoable), outside the
    # user's Conversation and tied to no message.
    action = await db.scalar(
        select(AssistantAction).where(AssistantAction.capability_name == "tasks.delete")
    )
    assert action is not None and action.message_id is None
    assert action.conversation_id != conversation.id
    notes = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert [(n["id"], n["state"]) for n in notes.json()["notes"]] == [(note_id, "resolved")]


async def test_rejecting_a_journal_staged_action_posts_nothing(client, auth_headers, db):
    note_id, pending_id, task_id = await _staged_delete(client, auth_headers, db)
    await _active_conversation_with_history(db)
    before = await _message_count(db)

    res = await client.post(
        f"/api/conversation/pending-actions/{pending_id}/reject", headers=auth_headers
    )

    assert res.json() == {"status": "rejected"}
    assert await _message_count(db) == before
    task = await db.get(Task, task_id)
    await db.refresh(task)
    assert task.deleted_at is None
    notes = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert [(n["id"], n["state"]) for n in notes.json()["notes"]] == [(note_id, "declined")]


async def test_answering_from_the_margin_never_creates_a_conversation(client, auth_headers, db):
    _, pending_id, _ = await _staged_delete(client, auth_headers, db)
    assert await _active_conversations(db) == []

    await client.post(
        f"/api/conversation/pending-actions/{pending_id}/reject", headers=auth_headers
    )

    assert await _active_conversations(db) == []


async def test_a_conversation_staged_action_still_gets_its_reply(client, auth_headers, db):
    conversation = await _active_conversation_with_history(db)
    made = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Gym", "priority": 3}
    )
    pending = await actions_service.create_pending(
        db,
        user_id=await _user_id(db),
        conversation_id=conversation.id,
        capability_name="tasks.delete",
        params={"task_id": made.json()["id"]},
        summary="Delete task Gym",
        items=[],
    )
    await db.commit()

    res = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve", headers=auth_headers
    )

    assert res.status_code == 200
    message = await db.get(Message, res.json()["message_id"])
    assert message.conversation_id == conversation.id
    assert message.content.startswith("Done — ")
