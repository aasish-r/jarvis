"""A confirmation card reloads with how its pending action ended (#577).

The card's View Reference is persisted when the action is staged, so the thread
must read the live ``PendingAction`` to say whether it is still open.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.domains.assistant_actions.models import PendingAction
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.tasks.models import Task

pytestmark = pytest.mark.asyncio


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _stage(client, db, user) -> tuple[str, str]:
    task = Task(user_id=user.id, title="QA phone test", status="confirmed")
    db.add(task)
    await db.flush()
    response = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(user.id),
        json={"component_id": "tasks.list", "action_id": "delete", "params": {"task_id": task.id}},
    )
    assert response.status_code == 200
    body = response.json()
    # A turn persists the card on its assistant message; the invoke route only
    # returns it, so persist it the way a turn would.
    conversation = await get_or_create_active(db, user.id)
    await append_message(
        db, conversation.id, "assistant", "Delete it?", view_references=body["views"]
    )
    await db.flush()
    return task.id, body["pending_action_id"]


async def _card_status(client, user, pending_id: str) -> str | None:
    thread = (await client.get("/api/conversation", headers=_headers(user.id))).json()
    cards = [
        ref
        for message in thread["messages"]
        for ref in message["view_references"]
        if ref["component_id"] == "assistant.confirmation"
        and ref["params"]["pending_action_id"] == pending_id
    ]
    assert len(cards) == 1
    return cards[0]["params"].get("status")


async def test_open_card_reads_pending(client, db, sample_user):
    _, pending_id = await _stage(client, db, sample_user)
    assert await _card_status(client, sample_user, pending_id) == "pending"


async def test_approved_card_reloads_as_approved_and_stale_taps_do_nothing(client, db, sample_user):
    task_id, pending_id = await _stage(client, db, sample_user)
    url = f"/api/conversation/pending-actions/{pending_id}"
    assert (
        await client.post(f"{url}/approve", headers=_headers(sample_user.id))
    ).status_code == 200
    assert await _card_status(client, sample_user, pending_id) == "approved"

    # A stale Delete / Cancel on the old card is refused and runs nothing.
    for verb in ("approve", "reject"):
        stale = await client.post(f"{url}/{verb}", headers=_headers(sample_user.id))
        assert stale.status_code in (404, 409)
    thread = (await client.get("/api/conversation", headers=_headers(sample_user.id))).json()
    done = [m for m in thread["messages"] if m["content"].startswith("Done")]
    assert len(done) == 1
    assert await _card_status(client, sample_user, pending_id) == "approved"
    assert task_id


async def test_rejected_card_reloads_as_rejected(client, db, sample_user):
    _, pending_id = await _stage(client, db, sample_user)
    url = f"/api/conversation/pending-actions/{pending_id}/reject"
    assert (await client.post(url, headers=_headers(sample_user.id))).status_code == 200
    assert await _card_status(client, sample_user, pending_id) == "rejected"


async def test_expired_card_reloads_as_expired_and_cannot_run(client, db, sample_user):
    _, pending_id = await _stage(client, db, sample_user)
    pending = (
        await db.execute(select(PendingAction).where(PendingAction.id == pending_id))
    ).scalar_one()
    pending.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()

    assert await _card_status(client, sample_user, pending_id) == "expired"
    url = f"/api/conversation/pending-actions/{pending_id}/approve"
    assert (await client.post(url, headers=_headers(sample_user.id))).status_code in (404, 409)
