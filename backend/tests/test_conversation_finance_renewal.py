"""Renewal prompts opened as a Conversation, and answered there (#521).

A bell ``finance_renewal`` item opens the ``finance.renewal`` Pane (the Bill, its
value ledger, the four answers). These tests pin the open route (view contract,
idempotency, 404/409), the Pane's tap through ``/actions/invoke`` for each
answer, the Assistant's words path (``finance.set_bill``), the per-turn context
block, and that nothing ever lands in a chat reply unasked (Ruling 20).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SetBillInput
from app.ai.turn_context import RENEWAL_HEADER, build_active_review
from app.core.auth.service import create_token
from app.domains.conversation.service import get_active, list_messages
from app.domains.finance import renewal, service
from app.domains.suggestions.finance_renewal import FINANCE_RENEWAL
from app.domains.suggestions.models import Suggestion

DAY = date(2026, 11, 19)
CYCLE = "2026-11-25"
COMPONENT = "finance.renewal"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _raised(db, user_id, *, name="Netflix"):
    bill = await service.create_bill(
        db,
        user_id,
        {
            "name": name,
            "amount_minor": 64_900,
            "due_on": date(2026, 11, 25),
            "recurrence": "yearly",
            "payee_match_key": "netflix",
        },
    )
    await service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": date(2026, 11, 2),
            "amount_minor": 64_900,
            "my_share_minor": 64_900,
            "direction": "expense",
            "merchant": "Netflix",
        },
    )
    (item,) = await renewal.raise_due_renewals(db, user_id, today=DAY)
    return bill, item


async def _open(client, user_id, item):
    return await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(user_id)
    )


async def _invoke(client, user_id, bill, answer):
    return await client.post(
        "/api/conversation/actions/invoke",
        json={
            "component_id": COMPONENT,
            "action_id": "answer",
            "params": {"bill_id": bill.id, "cycle": CYCLE, "answer": answer},
        },
        headers=_headers(user_id),
    )


async def _messages(client, user_id):
    return (await client.get("/api/conversation", headers=_headers(user_id))).json()["messages"]


# --- opening from the bell -------------------------------------------------------


async def test_opening_a_renewal_seeds_the_question_and_the_pane(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()

    response = await _open(client, sample_user.id, item)

    assert response.status_code == 200, response.text
    body = response.json()
    (view,) = body["views"]
    assert view["component_id"] == COMPONENT
    params = view["params"]
    assert params["bill"]["id"] == bill.id and params["cycle"] == CYCLE
    assert params["answered"] is False
    assert [option["answer"] for option in params["options"]] == [
        "keep",
        "cancel",
        "not_now",
        "never",
    ]
    assert params["value"]["paid_minor"] == 64_900
    assert params["value_label"].startswith("paid ₹649")
    assert [p["amount_minor"] for p in params["payments"]] == [64_900]
    (message,) = await _messages(client, sample_user.id)
    assert message["role"] == "assistant"
    assert "Worth renewing?" in message["content"]
    # The Bill's name never enters the transcript the model re-reads.
    assert "Netflix" not in message["content"]
    assert message["view_references"][0]["component_id"] == COMPONENT
    # Opening never answers.
    await db.refresh(item)
    assert item.status == "pending"


async def test_re_tapping_the_open_item_does_not_stack_prompts(client, db, sample_user):
    _bill, item = await _raised(db, sample_user.id)
    await db.commit()

    first = await _open(client, sample_user.id, item)
    second = await _open(client, sample_user.id, item)

    assert first.json()["message_id"] == second.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 1


async def test_opening_an_answered_or_foreign_item_is_refused(client, db, sample_user):
    from app.core.models import User

    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.commit()

    foreign = await _open(client, other.id, item)
    await renewal.answer_renewal(db, sample_user.id, bill.id, CYCLE, "keep")
    await db.commit()
    done = await _open(client, sample_user.id, item)

    assert foreign.status_code == 404
    assert done.status_code == 409


async def test_a_stopped_bill_resolves_the_stale_item_on_open(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    item.parsed_data = {**item.parsed_data}
    bill.is_active = False  # stopped by a path that did not run the service hook
    await db.commit()

    response = await _open(client, sample_user.id, item)

    assert response.status_code == 409
    assert response.json()["error"] == "already_resolved"
    await db.refresh(item)
    assert item.status == "dismissed"


async def test_a_renewal_is_opened_never_approved(client, db, sample_user):
    _bill, item = await _raised(db, sample_user.id)
    await db.commit()

    response = await client.post(
        f"/api/suggestions/{item.id}/approve", headers=_headers(sample_user.id)
    )

    assert response.status_code == 409
    assert response.json()["error"] == "opened_not_approved"


# --- answering in the Pane -----------------------------------------------------------


async def test_a_keep_tap_resolves_the_cycle_and_settles_the_pane(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)

    response = await _invoke(client, sample_user.id, bill, "keep")

    assert response.status_code == 200, response.text
    body = response.json()
    (view,) = body["views"]
    assert view["params"]["answered"] is True and view["params"]["answer"] == "keep"
    assert view["params"]["options"] == []
    await db.refresh(item)
    assert (item.status, item.parsed_data["answer"]) == ("approved", "keep")
    marker = (await _messages(client, sample_user.id))[-1]
    assert marker["content"] == "Kept the Bill."


async def test_a_cancel_tap_stops_the_bill_and_undo_puts_it_back(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)

    response = await _invoke(client, sample_user.id, bill, "cancel")

    assert response.status_code == 200, response.text
    body = response.json()
    assert "cancel with the provider" in body["output"]["summary"]
    await db.refresh(bill)
    assert bill.is_active is False
    marker = (await _messages(client, sample_user.id))[-1]
    assert marker["actions"][0]["undoable"] is True

    undo = await client.post(
        f"/api/conversation/actions/{body['action_id']}/undo", headers=_headers(sample_user.id)
    )
    assert undo.status_code == 200, undo.text
    await db.refresh(bill)
    assert bill.is_active is True


async def test_a_not_now_tap_persists(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)

    response = await _invoke(client, sample_user.id, bill, "not_now")

    assert response.status_code == 200, response.text
    # Reload from a fresh read: the answer is durable, not only in the session.
    rows = (
        (await db.execute(select(Suggestion).where(Suggestion.type == FINANCE_RENEWAL)))
        .scalars()
        .all()
    )
    await db.refresh(rows[0])
    assert (rows[0].status, rows[0].parsed_data["answer"]) == ("dismissed", "not_now")
    assert await renewal.raise_due_renewals(db, sample_user.id, today=DAY) == []


async def test_a_dont_raise_again_tap_sets_never_and_undo_turns_it_back_on(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)

    response = await _invoke(client, sample_user.id, bill, "never")

    assert response.status_code == 200, response.text
    await db.refresh(bill)
    assert bill.renewal_prompt == "never"
    undo = await client.post(
        f"/api/conversation/actions/{response.json()['action_id']}/undo",
        headers=_headers(sample_user.id),
    )
    assert undo.status_code == 200, undo.text
    await db.refresh(bill)
    assert bill.renewal_prompt == "on"


async def test_answering_twice_is_a_clean_refusal(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)
    await _invoke(client, sample_user.id, bill, "keep")

    again = await _invoke(client, sample_user.id, bill, "cancel")

    assert again.status_code >= 400
    await db.refresh(bill)
    assert bill.is_active is True


# --- in words: finance.set_bill -------------------------------------------------------


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=DAY)


async def test_set_bill_writes_renewal_prompt_and_clears_the_pending_item(db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    capability = build_default_registry().get("finance.set_bill")

    result = await capability.run(
        _context(db, sample_user), SetBillInput(bill_id=bill.id, renewal_prompt="never")
    )

    await db.refresh(bill)
    await db.refresh(item)
    assert bill.renewal_prompt == "never"
    assert item.status == "dismissed"
    # Undo puts the setting back.
    undo = build_default_registry().get(result.undo.capability)
    await undo.run(_context(db, sample_user), undo.input_schema.model_validate(result.undo.params))
    await db.refresh(bill)
    assert bill.renewal_prompt == "on"


def test_the_answer_capability_is_hidden_and_adds_no_visible_tool():
    registry = build_default_registry()

    assert registry.get("finance.answer_renewal").hidden is True
    assert [c.name for c in registry.all() if "renewal" in c.name and not c.hidden] == []


# --- the per-turn context ---------------------------------------------------------------


async def test_the_turn_context_names_the_open_renewal_and_its_value(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)
    conversation = await get_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)

    block = await build_active_review(db, sample_user.id, messages)

    assert RENEWAL_HEADER in block
    assert f"bill id: {bill.id}; renewal cycle: {CYCLE}" in block
    assert "yearly Bill of ₹649" in block
    assert "value this cycle: paid ₹649" in block
    assert "02 Nov ₹649" in block
    assert "Worth renewing?" in block
    assert "bill: Netflix" in block
    assert "set bill" in block


async def test_the_turn_context_carries_the_owners_money_values(client, db, sample_user):
    from app.domains.memory import service as memory_service

    _bill, item = await _raised(db, sample_user.id)
    await memory_service.remember(
        db,
        sample_user.id,
        {"text": "Happy paying 700 a month for things I use daily", "category": "money"},
    )
    await db.commit()
    await _open(client, sample_user.id, item)
    conversation = await get_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)

    block = await build_active_review(db, sample_user.id, messages)

    assert "money values: Happy paying 700 a month for things I use daily" in block


async def test_the_block_is_empty_once_answered_or_when_nothing_is_open(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    assert await build_active_review(db, sample_user.id, []) == ""
    await _open(client, sample_user.id, item)
    await _invoke(client, sample_user.id, bill, "keep")
    messages = await list_messages(db, (await get_active(db, sample_user.id)).id)

    assert await build_active_review(db, sample_user.id, messages) == ""


async def test_a_raised_renewal_never_appears_in_the_conversation_unasked(client, db, sample_user):
    await _raised(db, sample_user.id)
    await db.commit()

    # Raising touches the bell and the push only: no assistant message (Ruling 20).
    assert await _messages(client, sample_user.id) == []


async def test_undoing_a_not_now_reopens_the_prompt(client, db, sample_user):
    bill, item = await _raised(db, sample_user.id)
    await db.commit()
    await _open(client, sample_user.id, item)
    answered = await _invoke(client, sample_user.id, bill, "not_now")

    undo = await client.post(
        f"/api/conversation/actions/{answered.json()['action_id']}/undo",
        headers=_headers(sample_user.id),
    )

    assert undo.status_code == 200, undo.text
    await db.refresh(item)
    assert item.status == "pending" and "answer" not in item.parsed_data


# --- the Bill API -----------------------------------------------------------------------


async def test_the_bill_api_reads_and_writes_renewal_prompt(client, db, sample_user):
    headers = _headers(sample_user.id)
    created = await client.post(
        "/api/finance/bills",
        json={
            "name": "Prime",
            "amount_minor": 149_900,
            "due_on": "2027-03-01",
            "recurrence": "yearly",
            "renewal_prompt": "never",
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["renewal_prompt"] == "never"

    patched = await client.patch(
        f"/api/finance/bills/{created.json()['id']}",
        json={"renewal_prompt": "on"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["renewal_prompt"] == "on"
    bad = await client.patch(
        f"/api/finance/bills/{created.json()['id']}",
        json={"renewal_prompt": "sometimes"},
        headers=headers,
    )
    assert bad.status_code == 422
