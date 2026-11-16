"""Money questions opened as a Conversation, and answered there.

A bell Money item (``finance_review``) and a Money "Needs a look" row both open
the same ``finance.review`` Pane. These tests pin the seed routes (message +
view contract, idempotency, 404/409, owner scoping), the Pane's one-tap answer
through ``/actions/invoke``, the Assistant's answers through
``finance.update_expense`` (an option, an account's mine/not_mine, or the
owner's own words) with side effects identical to the Money screen's PATCH, the
undo of each, and the per-turn context block that tells the model what is open.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.turn_context import MONEY_REVIEW_HEADER, build_active_review
from app.core.auth.service import create_token
from app.core.models import User
from app.domains.conversation.service import get_active, list_messages
from app.domains.finance import service
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.suggestions.finance_review import FINANCE_REVIEW
from app.domains.suggestions.models import Suggestion

DAY = date(2026, 11, 12)
COMPONENT = "finance.review"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _card(db, user_id, *, last4="9556"):
    return await service.create_account(
        db,
        user_id,
        {
            "name": "HDFC Bank Credit Card",
            "kind": "credit_card",
            "institution": "HDFC Bank",
            "last4": last4,
            "discovered": True,
        },
    )


async def _waiting_on(db, user_id, account, *, merchant="Swiggy", amount=45000):
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": DAY,
            "merchant": merchant,
            "account_id": account.id,
            "source": "gmail",
            "status": "needs_review",
            "review_question": service.account_review_question(account),
            "review_options": service.account_review_options(),
        },
    )


async def _fuel_row(db, user_id, *, amount=388300):
    await service.ensure_default_heads(db, user_id)
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": DAY,
            "merchant": "HP Petrol",
            "counterparty": "HP Petrol",
            "source": "gmail",
            "status": "needs_review",
            "review_question": "₹3,883 at HP Petrol — fuel or travel?",
            "review_options": [
                {"label": "Fuel", "patch": {"head": "Fuel"}},
                {"label": "Travel", "patch": {"head": "Travel", "tags": ["trip"]}},
            ],
        },
    )


async def _item_for(db, user_id, ref_type, ref_id) -> Suggestion:
    rows = (
        (
            await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id, Suggestion.type == FINANCE_REVIEW
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        await db.refresh(row)
    (item,) = [
        row
        for row in rows
        if row.parsed_data.get("ref_type") == ref_type and row.parsed_data.get("ref_id") == ref_id
    ]
    return item


async def _messages(client, user_id):
    return (await client.get("/api/conversation", headers=_headers(user_id))).json()["messages"]


def _capability(name):
    capability = build_default_registry().get(name)
    assert capability is not None
    return capability


async def _run(db, user, name, params):
    capability = _capability(name)
    context = CapabilityContext(db=db, user_id=user.id, today=DAY)
    return await capability.run(context, capability.input_schema.model_validate(params))


async def _undo(db, user, result):
    return await _run(db, user, result.undo.capability, result.undo.params)


# --- opening from the bell --------------------------------------------------------


async def test_opening_a_bell_item_seeds_the_question_and_the_pane(client, db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    item = await _item_for(db, sample_user.id, "row", row.id)
    await db.commit()

    response = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )

    assert response.status_code == 200, response.text
    body = response.json()
    (view,) = body["views"]
    assert view["component_id"] == COMPONENT
    params = view["params"]
    assert params["transaction"]["id"] == row.id
    assert params["question"] == "₹3,883 at HP Petrol — fuel or travel?"
    assert [option["label"] for option in params["options"]] == ["Fuel", "Travel"]
    assert params["ref"] == {"type": "row", "id": row.id}
    assert params["answered"] is False
    assert params["evidence"] == []
    (message,) = await _messages(client, sample_user.id)
    assert message["id"] == body["message_id"]
    assert message["role"] == "assistant"
    assert "“₹3,883 at HP Petrol — fuel or travel?”" in message["content"]
    assert message["view_references"][0]["component_id"] == COMPONENT
    # Opening never answers: the item and the row still wait.
    await db.refresh(item)
    await db.refresh(row)
    assert item.status == "pending" and row.status == "needs_review"


async def test_re_tapping_the_open_item_does_not_stack_prompts(client, db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    item = await _item_for(db, sample_user.id, "row", row.id)
    await db.commit()
    url = f"/api/conversation/suggestions/{item.id}/open"

    first = await client.post(url, headers=_headers(sample_user.id))
    second = await client.post(url, headers=_headers(sample_user.id))

    assert second.status_code == 200
    assert second.json()["message_id"] == first.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 1


async def test_an_account_item_opens_its_newest_waiting_row(client, db, sample_user):
    card = await _card(db, sample_user.id)
    await _waiting_on(db, sample_user.id, card, merchant="Zomato")
    newest = await _waiting_on(db, sample_user.id, card)
    item = await _item_for(db, sample_user.id, "account", card.id)
    await db.commit()

    response = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )

    params = response.json()["views"][0]["params"]
    assert params["asks_account"] is True
    assert params["waiting_count"] == 2
    assert params["ref"] == {"type": "account", "id": card.id}
    assert params["transaction"]["id"] in {newest.id, item.parsed_data["transaction_id"]}
    assert [option["label"] for option in params["options"]] == ["Yes, mine", "Not mine"]
    (message,) = await _messages(client, sample_user.id)
    assert "“Is HDFC Bank ••9556 yours?” 2 payments wait on this" in message["content"]


async def test_an_item_answered_since_the_bell_synced_is_a_409_and_resolves(
    client, db, sample_user
):
    row = await _fuel_row(db, sample_user.id)
    item = await _item_for(db, sample_user.id, "row", row.id)
    row.status = "posted"  # answered by a path the bell has not seen yet
    await db.commit()

    response = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )

    assert response.status_code == 409
    assert response.json()["error"] == "already_resolved"
    await db.refresh(item)
    assert item.status == "approved"
    assert await _messages(client, sample_user.id) == []


async def test_a_resolved_or_unknown_item_is_refused(client, db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    item = await _item_for(db, sample_user.id, "row", row.id)
    await service.update_transaction(db, sample_user.id, row, {"head": "Fuel", "status": "posted"})
    await db.commit()

    resolved = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )
    unknown = await client.post(
        "/api/conversation/suggestions/nope/open", headers=_headers(sample_user.id)
    )
    assert resolved.status_code == 409
    assert unknown.status_code == 404


async def test_another_owners_item_or_row_is_a_404(client, db, sample_user):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    row = await _fuel_row(db, other.id)
    item = await _item_for(db, other.id, "row", row.id)
    await db.commit()

    by_item = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )
    by_row = await client.post(
        f"/api/conversation/finance/transactions/{row.id}/review",
        headers=_headers(sample_user.id),
    )
    assert by_item.status_code == 404
    assert by_row.status_code == 404


# --- opening from Money ---------------------------------------------------------


async def test_a_needs_a_look_row_opens_the_same_review(client, db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    await db.commit()

    response = await client.post(
        f"/api/conversation/finance/transactions/{row.id}/review",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200, response.text
    (view,) = response.json()["views"]
    assert view["component_id"] == COMPONENT
    assert view["params"]["transaction"]["id"] == row.id
    # The bell item for the same question re-shows it instead of a second prompt.
    item = await _item_for(db, sample_user.id, "row", row.id)
    again = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(sample_user.id)
    )
    assert again.json()["message_id"] == response.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 1


async def test_any_waiting_row_of_an_account_opens_the_accounts_question(client, db, sample_user):
    card = await _card(db, sample_user.id)
    older = await _waiting_on(db, sample_user.id, card, merchant="Zomato")
    await _waiting_on(db, sample_user.id, card)
    await db.commit()

    response = await client.post(
        f"/api/conversation/finance/transactions/{older.id}/review",
        headers=_headers(sample_user.id),
    )
    params = response.json()["views"][0]["params"]
    assert params["transaction"]["id"] == older.id
    assert params["ref"] == {"type": "account", "id": card.id}


async def test_a_row_that_no_longer_waits_or_is_gone_is_refused(client, db, sample_user):
    posted = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 10000, "occurred_on": DAY}
    )
    gone = await _fuel_row(db, sample_user.id)
    await service.soft_delete_transaction(db, gone)
    await db.commit()

    not_waiting = await client.post(
        f"/api/conversation/finance/transactions/{posted.id}/review",
        headers=_headers(sample_user.id),
    )
    deleted = await client.post(
        f"/api/conversation/finance/transactions/{gone.id}/review",
        headers=_headers(sample_user.id),
    )
    assert not_waiting.status_code == 409
    assert not_waiting.json()["error"] == "not_waiting"
    assert deleted.status_code == 404


# --- answering in the Pane (one tap) ----------------------------------------------


async def test_a_pane_tap_answers_like_money_and_moves_to_the_next_question(
    client, db, sample_user
):
    row = await _fuel_row(db, sample_user.id)
    following = await _fuel_row(db, sample_user.id, amount=120000)
    await db.commit()
    opened = await client.post(
        f"/api/conversation/finance/transactions/{row.id}/review",
        headers=_headers(sample_user.id),
    )
    assert opened.status_code == 200

    response = await client.post(
        "/api/conversation/actions/invoke",
        json={
            "component_id": COMPONENT,
            "action_id": "answer",
            "params": {"expense_id": row.id, "answer": "Travel"},
        },
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "executed" and body["action_id"] and body["message_id"]
    await db.refresh(row)
    head = await service.get_head(db, sample_user.id, row.head_id)
    assert (row.status, head.name, row.tags) == ("posted", "Travel", ["trip"])
    # The Pane moves on to the next open question.
    (view,) = body["views"]
    assert view["params"]["transaction"]["id"] == following.id
    assert body["output"]["next_question"]["transaction_id"] == following.id
    marker = (await _messages(client, sample_user.id))[-1]
    assert marker["content"] == "Answered “Travel”."
    assert marker["actions"][0]["undoable"] is True
    assert (await _item_for(db, sample_user.id, "row", row.id)).status == "approved"

    undo = await client.post(
        f"/api/conversation/actions/{body['action_id']}/undo",
        headers=_headers(sample_user.id),
    )
    assert undo.status_code == 200, undo.text
    await db.refresh(row)
    assert (row.status, row.head_id, row.tags) == ("needs_review", None, [])


# --- answering in chat: identical to the Money screen ------------------------------


async def _row_state(db, row: FinanceTransaction):
    await db.refresh(row)
    return (row.status, row.head_id, list(row.tags or []), row.direction, row.user_edited)


async def test_an_option_answer_matches_the_money_patch(client, db, sample_user):
    by_chat = await _fuel_row(db, sample_user.id)
    by_money = await _fuel_row(db, sample_user.id, amount=120000)
    await db.commit()

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": by_chat.id,
            "answer": "travel",
        },
    )
    response = await client.patch(
        f"/api/finance/transactions/{by_money.id}",
        json={"head": "Travel", "tags": ["trip"], "status": "posted"},
        headers=_headers(sample_user.id),
    )
    assert response.status_code == 200

    assert await _row_state(db, by_chat) == await _row_state(db, by_money)
    assert (await _item_for(db, sample_user.id, "row", by_chat.id)).status == "approved"
    assert result.output["open_count"] == 1  # by_money was still waiting then
    assert result.undo.capability == "finance.restore_review"


async def test_own_words_answer_posts_and_reclassifies(db, sample_user):
    row = await _fuel_row(db, sample_user.id)

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": row.id,
            "title": "Fuel at HP",
            "head": "Travel",
            "counterparty": "HP Petrol Pump",
            "status": "posted",
        },
    )

    await db.refresh(row)
    head = await service.get_head(db, sample_user.id, row.head_id)
    assert (row.status, row.title, head.name, row.counterparty, row.user_edited) == (
        "posted",
        "Fuel at HP",
        "Travel",
        "HP Petrol Pump",
        True,
    )
    assert "no longer needs a look" in result.output["summary"]
    assert (await _item_for(db, sample_user.id, "row", row.id)).status == "approved"

    await _undo(db, sample_user, result)
    await db.refresh(row)
    assert (row.status, row.title, row.head_id, row.counterparty) == (
        "needs_review",
        None,
        None,
        "HP Petrol",
    )
    # The undo puts the question back in the bell.
    assert (await _item_for(db, sample_user.id, "row", row.id)).status == "pending"


async def test_an_edit_that_does_not_post_keeps_the_question_open(db, sample_user):
    row = await _fuel_row(db, sample_user.id)

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": row.id,
            "title": "Fuel at HP",
        },
    )

    await db.refresh(row)
    assert row.status == "needs_review"
    assert "still needs a look" in result.output["summary"]
    assert result.views[0].params["transaction"]["id"] == row.id


async def test_mine_confirms_the_account_and_posts_every_waiting_row(client, db, sample_user):
    card = await _card(db, sample_user.id)
    rows = [await _waiting_on(db, sample_user.id, card) for _ in range(3)]
    twin = await _card(db, sample_user.id, last4="1111")
    twin_rows = [await _waiting_on(db, sample_user.id, twin) for _ in range(3)]
    await db.commit()

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": rows[0].id,
            "answer": "mine",
        },
    )
    response = await client.patch(
        f"/api/finance/transactions/{twin_rows[0].id}",
        json={"account_answer": "mine", "status": "posted"},
        headers=_headers(sample_user.id),
    )
    assert response.status_code == 200

    for account, waiting in ((card, rows), (twin, twin_rows)):
        await db.refresh(account)
        assert account.discovered is False
        for row in waiting:
            await db.refresh(row)
            assert row.status == "posted"
        assert (await _item_for(db, sample_user.id, "account", account.id)).status == "approved"
    assert result.output["summary"].startswith("Confirmed the account is yours")

    await _undo(db, sample_user, result)
    await db.refresh(card)
    assert card.discovered is True
    for row in rows:
        await db.refresh(row)
        assert row.status == "needs_review"
    assert (await _item_for(db, sample_user.id, "account", card.id)).status == "pending"


async def test_not_mine_archives_the_account_and_undo_brings_it_back(db, sample_user):
    card = await _card(db, sample_user.id)
    rows = [await _waiting_on(db, sample_user.id, card) for _ in range(2)]

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": rows[1].id,
            "answer": "Not mine",
        },
    )

    await db.refresh(card)
    assert card.is_archived is True
    for row in rows:
        await db.refresh(row)
        assert row.deleted_at is not None
    assert (await _item_for(db, sample_user.id, "account", card.id)).status == "dismissed"
    assert result.views[0].params["removed"] is True

    await _undo(db, sample_user, result)
    await db.refresh(card)
    assert (card.is_archived, card.discovered) == (False, True)
    for row in rows:
        await db.refresh(row)
        assert row.deleted_at is None and row.status == "needs_review"
    assert (await _item_for(db, sample_user.id, "account", card.id)).status == "pending"


async def test_an_answer_that_is_not_one_of_the_options_is_refused(db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    import pytest

    with pytest.raises(ValueError, match="not one of this question's answers"):
        await _run(
            db,
            sample_user,
            "finance.update_expense",
            {
                "expense_id": row.id,
                "answer": "Groceries",
            },
        )
    await db.refresh(row)
    assert row.status == "needs_review"


async def test_an_answer_on_a_row_that_no_longer_waits_is_refused(db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    await service.update_transaction(db, sample_user.id, row, {"head": "Fuel", "status": "posted"})
    import pytest

    with pytest.raises(ValueError, match="no longer needs a look"):
        await _run(
            db,
            sample_user,
            "finance.update_expense",
            {
                "expense_id": row.id,
                "answer": "Fuel",
            },
        )


async def test_no_id_means_the_question_open_in_the_panel(client, db, sample_user):
    row = await _fuel_row(db, sample_user.id)
    await db.commit()
    await client.post(
        f"/api/conversation/finance/transactions/{row.id}/review",
        headers=_headers(sample_user.id),
    )

    await _run(db, sample_user, "finance.update_expense", {"answer": "Fuel"})

    await db.refresh(row)
    assert row.status == "posted"


async def test_no_id_and_no_open_question_is_a_model_readable_error(db, sample_user):
    import pytest

    with pytest.raises(ValueError, match="No Money question is open"):
        await _run(db, sample_user, "finance.update_expense", {"answer": "Fuel"})


async def test_correcting_a_posted_row_keeps_the_old_undo_and_overview(db, sample_user):
    row = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 10000, "occurred_on": DAY, "counterparty": "Amma"}
    )

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {
            "expense_id": row.id,
            "counterparty": "Mom",
        },
    )

    assert result.views[0].component_id == "finance.overview"
    assert result.undo.capability == "finance.update_expense"
    assert result.undo.params["counterparty"] == "Amma"


# --- the model is told what is open -------------------------------------------------


async def test_the_turn_context_names_the_open_money_question(client, db, sample_user):
    card = await _card(db, sample_user.id)
    row = await _waiting_on(db, sample_user.id, card)
    await db.commit()
    await client.post(
        f"/api/conversation/finance/transactions/{row.id}/review",
        headers=_headers(sample_user.id),
    )
    conversation = await get_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)

    block = await build_active_review(db, sample_user.id, messages)

    assert block.startswith(MONEY_REVIEW_HEADER)
    assert f"transaction id: {row.id}" in block
    assert '"Is HDFC Bank ••9556 yours?"' in block
    assert '"Yes, mine" | "Not mine"' in block
    assert "1 payment(s) on this account wait" in block

    # Once answered, the block goes quiet.
    await service.update_transaction(
        db, sample_user.id, row, {"account_answer": "mine", "status": "posted"}
    )
    assert await build_active_review(db, sample_user.id, messages) == ""


async def test_the_account_rows_are_the_owners_only(db, sample_user):
    # Sanity: discovered accounts and their questions never cross owners.
    other = User(email="third@example.com", password_hash="x", name="Third")
    db.add(other)
    await db.flush()
    card = await _card(db, other.id)
    await _waiting_on(db, other.id, card)
    import pytest

    with pytest.raises(ValueError):
        await _run(
            db,
            sample_user,
            "finance.update_expense",
            {
                "expense_id": (
                    await db.execute(
                        select(FinanceTransaction.id).where(FinanceTransaction.user_id == other.id)
                    )
                ).scalar_one(),
                "answer": "Not mine",
            },
        )
    assert (await db.get(FinanceAccount, card.id)).is_archived is False
