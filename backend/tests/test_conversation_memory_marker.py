"""#556: the marker for a memory save names its group and the memory it saved.

A ``memory.remember`` action under an Assistant reply reads "Saved under
Planning" and carries the saved memory's id, so the Conversation can open that
memory in the Pane. A private save reads "Saved privately" and never carries
its value. Driven through the real trust spine and ``GET /api/conversation``.
"""

import pytest

from app.ai import trust
from app.ai.capabilities import get_capability_registry
from app.core.auth.service import create_token
from app.domains.conversation import service as conversation_service
from app.domains.memory import service as memory_service


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _remember_in_turn(db, user_id: str, **params) -> str:
    """Run memory.remember as a turn does and attach its action to the reply."""
    conversation = await conversation_service.get_or_create_active(db, user_id)
    await conversation_service.append_message(db, conversation.id, "user", "remember this")
    capability = get_capability_registry().get("memory.remember")
    result = await trust.execute(
        db,
        user_id=user_id,
        conversation_id=conversation.id,
        capability=capability,
        params=capability.input_schema(**params),
    )
    assert result.action is not None
    reply = await conversation_service.append_message(db, conversation.id, "assistant", "Done.")
    result.action.message_id = reply.id
    await db.flush()
    return reply.id


async def _marker(client, user_id: str, message_id: str) -> dict:
    thread = await client.get("/api/conversation", headers=_headers(user_id))
    assert thread.status_code == 200
    message = next(m for m in thread.json()["messages"] if m["id"] == message_id)
    [action] = message["actions"]
    return action


@pytest.mark.asyncio
async def test_a_memory_save_reads_saved_under_its_group(client, db, sample_user):
    message_id = await _remember_in_turn(
        db, sample_user.id, text="No meetings before 10", domain="planning"
    )

    action = await _marker(client, sample_user.id, message_id)

    assert action["label"] == "Saved under Planning"
    assert action["undoable"] is True
    memory = await memory_service.get_memory(db, sample_user.id, action["memory"]["memory_id"])
    assert memory is not None and memory.text == "No meetings before 10"
    assert action["memory"] == {
        "memory_id": memory.id,
        "saved_under": "Planning",
        "private": False,
        "active": True,
    }


@pytest.mark.asyncio
async def test_the_marker_follows_the_memory_when_it_moves_or_is_forgotten(client, db, sample_user):
    message_id = await _remember_in_turn(
        db, sample_user.id, text="Rent is due on the 5th", domain="money"
    )
    action = await _marker(client, sample_user.id, message_id)
    memory_id = action["memory"]["memory_id"]

    memory = await memory_service.get_memory(db, sample_user.id, memory_id)
    await memory_service.update_memory(db, memory, {"domain": "planning"})
    moved = await _marker(client, sample_user.id, message_id)
    assert moved["label"] == "Saved under Planning"

    await memory_service.forget_memory(db, memory)
    forgotten = await _marker(client, sample_user.id, message_id)
    assert forgotten["memory"]["active"] is False


@pytest.mark.asyncio
async def test_a_private_save_reads_saved_privately_and_carries_no_value(client, db, sample_user):
    message_id = await _remember_in_turn(db, sample_user.id, text="Samantha", private="first_name")

    thread = await client.get("/api/conversation", headers=_headers(sample_user.id))
    action = await _marker(client, sample_user.id, message_id)

    assert action["label"] == "Saved privately"
    assert action["memory"]["private"] is True
    assert action["memory"]["saved_under"] is None
    assert action["memory"]["active"] is False
    assert "Samantha" not in thread.text
