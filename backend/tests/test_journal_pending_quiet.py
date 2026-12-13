"""Approving or rejecting a journal-staged action is quiet (#549 T6, ADR-0059 §6).

A destructive write the journal staged lives in the day's hidden journal thread.
The Journal margin answers it through the Conversation's own
``/api/conversation/pending-actions/{id}/approve|reject`` routes; doing so must
apply (or drop) the action and post nothing into the user's Conversation. A
pending action staged by a Conversation turn keeps its "Deleted …" reply.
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
    assert message.content == "Deleted task Gym."


# --- every margin write runs in, and is recorded under, the day's thread -------


async def _journal_thread(db) -> Conversation | None:
    return await db.scalar(
        select(Conversation).where(
            Conversation.status == "journal", Conversation.journal_day == DAY
        )
    )


async def _chosen_create(client, auth_headers, db) -> str:
    """A note's ``tasks.create`` choice tapped before any read made the thread."""
    await client.put(f"/api/journal/{DAY}", headers=auth_headers, json={"text": "Call Mum."})
    user_id = await _user_id(db)
    entry = await journal_service.get_entry(db, user_id, DAY)
    note = JournalNote(
        user_id=user_id,
        entry_date=DAY,
        input_source_id=entry.id,
        source_line="Call Mum.",
        state="needs_ok",
        label="Call Mum: when?",
        choices=[
            {
                "id": "sat",
                "label": "Saturday",
                "capability": "tasks.create",
                "params": {"title": "Call Mum", "due_date": "2026-11-21"},
            }
        ],
    )
    db.add(note)
    await db.commit()
    assert await _journal_thread(db) is None
    chosen = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )
    assert chosen.status_code == 200
    return chosen.json()["assistant_action_id"]


async def test_a_margin_choice_records_its_action_in_the_days_journal_thread(
    client, auth_headers, db
):
    action_id = await _chosen_create(client, auth_headers, db)

    thread = await _journal_thread(db)
    action = await db.get(AssistantAction, action_id)
    assert thread is not None and action.conversation_id == thread.id


async def test_undoing_a_margin_choice_never_creates_a_conversation(client, auth_headers, db):
    action_id = await _chosen_create(client, auth_headers, db)
    before = await _message_count(db)

    undo = await client.post(f"/api/conversation/actions/{action_id}/undo", headers=auth_headers)

    assert undo.status_code == 200 and undo.json()["message_id"] is None
    assert await _active_conversations(db) == []
    assert await _message_count(db) == before


async def test_undoing_a_margin_action_recorded_without_a_thread_stays_quiet(
    client, auth_headers, db
):
    """An older row recorded no thread: the note that holds it still marks it journal."""
    action_id = await _chosen_create(client, auth_headers, db)
    action = await db.get(AssistantAction, action_id)
    action.conversation_id = None
    await db.commit()

    undo = await client.post(f"/api/conversation/actions/{action_id}/undo", headers=auth_headers)

    assert undo.status_code == 200
    assert await _active_conversations(db) == []


async def test_a_staged_margin_choice_and_its_approval_carry_the_journal_thread(
    client, auth_headers, db
):
    _, pending_id, _ = await _staged_delete(client, auth_headers, db)
    thread = await _journal_thread(db)
    pending = await actions_service.get_active_pending(db, pending_id)
    assert thread is not None and pending.conversation_id == thread.id

    await client.post(
        f"/api/conversation/pending-actions/{pending_id}/approve", headers=auth_headers
    )
    action = await db.scalar(
        select(AssistantAction).where(AssistantAction.capability_name == "tasks.delete")
    )
    undo = await client.post(f"/api/conversation/actions/{action.id}/undo", headers=auth_headers)

    assert action.conversation_id == thread.id
    assert undo.status_code == 200
    assert await _active_conversations(db) == []


async def test_approving_a_note_staged_without_a_thread_records_in_the_journal_thread(
    client, auth_headers, db
):
    """An older staged row recorded no thread: approval still runs in the day's thread."""
    _, pending_id, _ = await _staged_delete(client, auth_headers, db)
    pending = await actions_service.get_active_pending(db, pending_id)
    pending.conversation_id = None
    await db.commit()

    res = await client.post(
        f"/api/conversation/pending-actions/{pending_id}/approve", headers=auth_headers
    )

    assert res.status_code == 200 and res.json()["message_id"] is None
    action = await db.scalar(
        select(AssistantAction).where(AssistantAction.capability_name == "tasks.delete")
    )
    thread = await _journal_thread(db)
    assert thread is not None and action.conversation_id == thread.id
    assert await _active_conversations(db) == []
