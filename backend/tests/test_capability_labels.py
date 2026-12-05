"""#567: every write the owner can see has a human label; the receipt uses it."""

from collections import Counter

import pytest

from app.ai import trust
from app.ai.capabilities import get_capability_registry
from app.ai.capabilities.contract import PermissionScope
from app.core.auth.service import create_token
from app.domains.conversation import service as conversation_service
from app.domains.finance import service as finance_service


def _owner_visible_writes():
    return [
        c
        for c in get_capability_registry().all()
        if c.permission_scope is not PermissionScope.read
        and not c.hidden
        and not c.description.startswith("Internal:")
    ]


def test_every_owner_visible_write_has_a_human_label():
    writes = _owner_visible_writes()
    assert writes
    for capability in writes:
        label = capability.label
        assert label, f"{capability.name} has no label"
        assert "." not in label and "_" not in label, capability.name
        assert len(label) <= 40, capability.name
        assert len(label.split()) <= 4, capability.name
        assert label[0].isupper(), capability.name


def test_labels_are_unique_within_a_namespace():
    seen = Counter((c.name.split(".")[0], c.label) for c in _owner_visible_writes())
    assert [key for key, count in seen.items() if count > 1] == []


def test_summarize_falls_back_to_the_label_before_the_description():
    capability = get_capability_registry().get("finance.rename_account")
    assert capability.summarize is None
    assert trust.summarize(capability, None) == "Rename account"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _run_in_turn(db, user_id: str, capability_name: str, **params):
    conversation = await conversation_service.get_or_create_active(db, user_id)
    await conversation_service.append_message(db, conversation.id, "user", "do it")
    capability = get_capability_registry().get(capability_name)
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
    return reply.id, result.action.id


async def _actions(client, user_id: str) -> list[dict]:
    thread = await client.get("/api/conversation", headers=_headers(user_id))
    assert thread.status_code == 200
    return [a for m in thread.json()["messages"] for a in m.get("actions", [])]


@pytest.mark.asyncio
async def test_a_rename_receipt_and_its_undo_use_the_label(client, db, sample_user):
    uid = sample_user.id
    await finance_service.create_account(
        db,
        uid,
        {"kind": "credit_card", "name": "HDFC Credit Card", "institution": "HDFC", "last4": "6148"},
    )
    _, action_id = await _run_in_turn(
        db, uid, "finance.rename_account", account="6148", name="Millennia"
    )
    await db.commit()

    [action] = await _actions(client, uid)
    assert action["label"] == "Rename account"
    assert action["undoable"] is True

    undo = await client.post(f"/api/conversation/actions/{action_id}/undo", headers=_headers(uid))
    assert undo.status_code == 200, undo.text
    texts = [
        m["content"]
        for m in (await client.get("/api/conversation", headers=_headers(uid))).json()["messages"]
    ]
    assert "Undone — rename account." in texts


@pytest.mark.asyncio
async def test_a_logging_write_keeps_its_day_suffix(client, db, sample_user):
    await _run_in_turn(db, sample_user.id, "fitness.log_weight", weight_kg=70)
    await db.commit()

    [action] = await _actions(client, sample_user.id)
    assert action["label"].startswith("Log weight · for ")
