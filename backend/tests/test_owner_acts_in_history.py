"""The owner's taps in the app read as the owner's acts in the next turn (#577).

Phone, 14 Dec 2026: after the owner tapped Delete on a confirmation card, the
next turn ("what time is it?") said "I called the delete tool without a clear
confirmation" and that the "Done — delete 'qa final check'." line was garbled.
The history showed the model's own request, then a delete call and a "Done"
line, with no approval in between. The tap is now a short user-role event
before the result line, and the result line uses the action's own words.
"""

from app.ai.assistant import (
    ASSISTANT_SYSTEM_PROMPT,
    EARLIER_CALL_NOTE,
    UNBACKED_CLAIM_CORRECTION,
    stream_turn,
)
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk
from app.core.auth.service import create_token
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.tasks.models import Task


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _stage_delete(client, db, user) -> str:
    task = Task(user_id=user.id, title="QA final check", status="confirmed")
    db.add(task)
    await db.flush()
    response = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(user.id),
        json={"component_id": "tasks.list", "action_id": "delete", "params": {"task_id": task.id}},
    )
    body = response.json()
    conversation = await get_or_create_active(db, user.id)
    await append_message(
        db, conversation.id, "assistant", "Delete it?", view_references=body["views"]
    )
    await db.flush()
    return body["pending_action_id"]


class _RecordingLLM:
    def __init__(self) -> None:
        self.history: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.history = [dict(m) for m in messages]
        yield ChatChunk(text="It is 03:05.")


async def _next_turn_history(db, user) -> list[dict]:
    llm = _RecordingLLM()
    events = [
        e async for e in stream_turn(db, user.id, "what time is it?", llm, build_default_registry())
    ]
    assert events[-1].type == "done"
    return llm.history


def _owner_act_before(history: list[dict], line: str) -> str:
    """The user-role event just before ``line`` and its replayed calls."""
    at = next(i for i, m in enumerate(history) if m["role"] == "assistant" and m["content"] == line)
    i = at - 1
    while history[i]["role"] == "tool":
        assert history[i]["content"] == EARLIER_CALL_NOTE
        i -= 1
    if history[i].get("tool_calls"):
        i -= 1
    assert history[i]["role"] == "user"
    return history[i]["content"]


async def _thread(client, user) -> list[dict]:
    return (await client.get("/api/conversation", headers=_headers(user.id))).json()["messages"]


async def test_an_approved_card_is_the_owners_act_then_a_labelled_result(client, db, sample_user):
    pending_id = await _stage_delete(client, db, sample_user)
    url = f"/api/conversation/pending-actions/{pending_id}/approve"
    assert (await client.post(url, headers=_headers(sample_user.id))).status_code == 200

    history = await _next_turn_history(db, sample_user)
    assert _owner_act_before(history, "Deleted 'QA final check'.") == (
        "[In the app] I approved this on the card: Delete 'QA final check'."
    )
    # The event is for the model only: the thread the owner sees is unchanged.
    thread = await _thread(client, sample_user)
    assert [m["role"] for m in thread][:2] == ["assistant", "assistant"]
    assert thread[1]["content"] == "Deleted 'QA final check'."
    assert all(m["role"] != "owner_act" for m in thread)


async def test_a_cancelled_card_is_the_owners_act(client, db, sample_user):
    pending_id = await _stage_delete(client, db, sample_user)
    url = f"/api/conversation/pending-actions/{pending_id}/reject"
    assert (await client.post(url, headers=_headers(sample_user.id))).status_code == 200

    history = await _next_turn_history(db, sample_user)
    assert _owner_act_before(history, "Okay, I won't do that.") == (
        "[In the app] I cancelled this on the card: Delete 'QA final check'."
    )
    assert all(m["role"] != "owner_act" for m in await _thread(client, sample_user))


async def test_an_undo_is_the_owners_act(client, db, sample_user):
    pending_id = await _stage_delete(client, db, sample_user)
    await client.post(
        f"/api/conversation/pending-actions/{pending_id}/approve", headers=_headers(sample_user.id)
    )
    action_id = next(a["id"] for m in await _thread(client, sample_user) for a in m["actions"])
    undone = await client.post(
        f"/api/conversation/actions/{action_id}/undo", headers=_headers(sample_user.id)
    )
    assert undone.status_code == 200

    history = await _next_turn_history(db, sample_user)
    line = next(m["content"] for m in history if (m.get("content") or "").startswith("Undone"))
    assert _owner_act_before(history, line) == "[In the app] I tapped Undo on: Delete task."
    assert _owner_act_before(history, "Deleted 'QA final check'.").startswith(
        "[In the app] I approved"
    )


async def test_a_card_tap_is_the_owners_act(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Tapped", status="confirmed")
    db.add(task)
    await db.flush()
    tapped = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(sample_user.id),
        json={
            "component_id": "tasks.list",
            "action_id": "bulk_complete",
            "params": {"ids": [task.id]},
        },
    )
    assert tapped.json()["status"] == "executed"
    thread = await _thread(client, sample_user)
    line = next(m["content"] for m in thread if m["id"] == tapped.json()["message_id"])

    history = await _next_turn_history(db, sample_user)
    assert _owner_act_before(history, line) == f"[In the app] I tapped this on the card: {line}"


def test_prompt_reads_earlier_replies_as_true_and_answers_first():
    # #564's protection stays.
    assert "never take it back or call it unchecked" in ASSISTANT_SYSTEM_PROMPT
    assert "Earlier replies were true when written" in ASSISTANT_SYSTEM_PROMPT
    assert "'[In the app]'" in ASSISTANT_SYSTEM_PROMPT
    assert "Answer the question asked first" in ASSISTANT_SYSTEM_PROMPT
    assert "never as a correction of yourself" in ASSISTANT_SYSTEM_PROMPT


def test_claim_check_lets_a_state_description_stand():
    """Phone: "what's on my plate today?" after Finish on the chip got only "Nothing
    was changed in this turn… Correction: …": the claim check fired on a reply that
    described state, and its re-prompt asked for a confession instead of the answer."""
    assert "give the same full answer again" in UNBACKED_CLAIM_CORRECTION
    assert "never open with what was or was not changed" in UNBACKED_CLAIM_CORRECTION
    assert "nothing was saved" in UNBACKED_CLAIM_CORRECTION
