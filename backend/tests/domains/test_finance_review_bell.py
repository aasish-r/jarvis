"""Money questions in the bell (``finance_review``).

The finance domain mirrors its open questions into a few ordinary bell
suggestions after every ledger write. These tests pin the mirror's contract:
one item per question (an account's question is one item however many rows wait
on it), no duplicates however often it re-runs, a cap that keeps a backfill out
of the bell (with the remainder counted for "N more on Money"), self-resolution
on every path a question can go away by, the owner's "not now" sticking, bell
order, and the capture path raising items without knowing about the bell.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from app.core.auth.service import create_token
from app.domains.finance import service
from app.domains.finance.models import FinanceTransaction
from app.domains.finance.review_bell import MAX_MONEY_ITEMS, sync_review_bell
from app.domains.suggestions import service as suggestions_service
from app.domains.suggestions.finance_review import FINANCE_REVIEW
from app.domains.suggestions.models import Suggestion
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import PASSWORD, _run

DAY = date(2026, 11, 12)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _discovered_card(db, user_id, *, last4="9556"):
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


async def _waiting_on_account(db, user_id, account, *, amount=388300, day=DAY):
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": day,
            "merchant": "Sri Sita Rama Fuels",
            "account_id": account.id,
            "source": "gmail",
            "status": "needs_review",
            "review_question": service.account_review_question(account),
            "review_options": service.account_review_options(),
        },
    )


def _pump(amount: int) -> str:
    """A payee per amount: one payee's type questions are one question (a payee
    group), so rows meant as separate questions name separate payees."""
    if amount == 388300:
        return "HP Petrol"
    return "Pump " + "".join(chr(ord("a") + int(digit)) for digit in str(amount))


async def _row_question(db, user_id, *, amount=388300, day=DAY, merchant=None):
    merchant = merchant or _pump(amount)
    await service.ensure_default_heads(db, user_id)
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": day,
            "merchant": merchant,
            "source": "gmail",
            "status": "needs_review",
            "review_question": f"₹{amount // 100:,} at {merchant} — fuel or travel?",
            "review_options": [
                {"label": "Fuel", "patch": {"head": "Fuel"}},
                {"label": "Travel", "patch": {"head": "Travel"}},
            ],
        },
    )


async def _items(db, user_id, *, status: str | None = "pending") -> list[Suggestion]:
    # The bell is reconciled once per transaction, just before it commits.
    await db.commit()
    statement = select(Suggestion).where(
        Suggestion.user_id == user_id, Suggestion.type == FINANCE_REVIEW
    )
    if status is not None:
        statement = statement.where(Suggestion.status == status)
    rows = (await db.execute(statement.order_by(Suggestion.created_at))).scalars().all()
    for row in rows:
        await db.refresh(row)
    return list(rows)


def _keys(items: list[Suggestion]) -> list[tuple[str, str]]:
    return [(item.parsed_data["ref_type"], item.parsed_data["ref_id"]) for item in items]


# --- raising ------------------------------------------------------------------


async def test_one_item_per_account_question_however_many_rows_wait(db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    for offset in range(3):
        await _waiting_on_account(db, sample_user.id, card, day=DAY - timedelta(days=offset))

    (item,) = await _items(db, sample_user.id)
    assert item.parsed_data["ref_type"] == "account"
    assert item.parsed_data["ref_id"] == card.id
    assert item.parsed_data["waiting_count"] == 3
    assert item.body_text == "Is HDFC Bank ••9556 yours? 3 payments wait on this."


async def test_one_item_per_row_question(db, sample_user):
    first = await _row_question(db, sample_user.id, amount=388300)
    second = await _row_question(db, sample_user.id, amount=120000, merchant="Indian Oil")

    items = await _items(db, sample_user.id)
    assert sorted(_keys(items)) == sorted([("row", first.id), ("row", second.id)])
    assert {item.body_text for item in items} == {
        first.review_question,
        second.review_question,
    }


async def test_rerunning_the_sync_never_duplicates_an_item(db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    await _row_question(db, sample_user.id)
    assert len(await _items(db, sample_user.id)) == 2

    for _ in range(3):
        assert await sync_review_bell(db, sample_user.id) is False
    assert len(await _items(db, sample_user.id)) == 2

    # A stray duplicate (a racing writer) is resolved; one item per key stays.
    (account_item,) = [
        item
        for item in await _items(db, sample_user.id)
        if item.parsed_data["ref_type"] == "account"
    ]
    db.add(
        Suggestion(
            user_id=sample_user.id,
            type=FINANCE_REVIEW,
            body_text="dup",
            parsed_data=dict(account_item.parsed_data),
        )
    )
    await db.flush()
    assert await sync_review_bell(db, sample_user.id) is True
    pending = await _items(db, sample_user.id)
    assert sorted(key[0] for key in _keys(pending)) == ["account", "row"]
    (duplicate,) = await _items(db, sample_user.id, status="dismissed")
    assert duplicate.parsed_data["resolved_by"] == "system"


async def test_an_accounts_waiting_count_follows_new_rows(db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    (item,) = await _items(db, sample_user.id)
    assert item.body_text.endswith("1 payment waits on this.")

    await _waiting_on_account(db, sample_user.id, card, day=DAY - timedelta(days=1))
    (same,) = await _items(db, sample_user.id)
    assert same.id == item.id
    assert same.parsed_data["waiting_count"] == 2
    assert same.body_text.endswith("2 payments wait on this.")


# --- never floods ---------------------------------------------------------------


async def test_a_backfill_raises_a_few_items_and_counts_the_rest(db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    for offset in range(40):
        await _waiting_on_account(db, sample_user.id, card, day=DAY - timedelta(days=offset))
    rows = [
        await _row_question(
            db, sample_user.id, amount=100000 + offset, day=DAY - timedelta(days=offset)
        )
        for offset in range(10)
    ]

    items = await _items(db, sample_user.id)
    assert len(items) == MAX_MONEY_ITEMS
    # The account question always gets an item; row questions fill the rest.
    assert items[0].parsed_data["ref_type"] == "account"
    assert sum(1 for item in items if item.parsed_data["ref_type"] == "row") == MAX_MONEY_ITEMS - 1
    # 11 open questions (1 account + 10 rows), 3 in the bell: 8 more on Money.
    assert {item.parsed_data["queue_remaining"] for item in items} == {8}

    # Answering a row frees its slot for the next question; the others stay put.
    raised = {item.id for item in items}
    answered = next(row for row in rows if ("row", row.id) in _keys(items))
    await service.update_transaction(
        db, sample_user.id, answered, {"head": "Fuel", "status": "posted"}
    )
    after = await _items(db, sample_user.id)
    assert len(after) == MAX_MONEY_ITEMS
    assert len(raised & {item.id for item in after}) == MAX_MONEY_ITEMS - 1
    assert {item.parsed_data["queue_remaining"] for item in after} == {7}


async def test_account_questions_are_raised_even_when_rows_fill_the_bell(db, sample_user):
    for offset in range(MAX_MONEY_ITEMS):
        await _row_question(db, sample_user.id, amount=100000 + offset)
    assert len(await _items(db, sample_user.id)) == MAX_MONEY_ITEMS
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)

    items = await _items(db, sample_user.id)
    assert ("account", card.id) in _keys(items)
    assert len(items) == MAX_MONEY_ITEMS + 1


async def test_one_reconcile_raises_account_questions_first(db, sample_user):
    # A capture pass stages rows and accounts in one transaction: one reconcile.
    for offset in range(MAX_MONEY_ITEMS):
        await _row_question(db, sample_user.id, amount=100000 + offset)
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)

    items = await _items(db, sample_user.id)
    assert len(items) == MAX_MONEY_ITEMS
    assert ("account", card.id) in _keys(items)
    assert {item.parsed_data["queue_remaining"] for item in items} == {1}


# --- self-resolution, by every path -------------------------------------------


async def _resolved(db, user_id, key):
    items = [item for item in await _items(db, user_id, status=None) if _keys([item])[0] == key]
    assert len(items) == 1
    return items[0]


async def test_answering_on_money_resolves_the_item(client, db, sample_user):
    row = await _row_question(db, sample_user.id)
    await db.commit()

    response = await client.patch(
        f"/api/finance/transactions/{row.id}",
        json={"head": "Fuel", "status": "posted"},
        headers=_headers(sample_user.id),
    )
    assert response.status_code == 200, response.text
    item = await _resolved(db, sample_user.id, ("row", row.id))
    assert item.status == "approved"
    assert item.parsed_data["resolved_by"] == "system"
    assert "suggestions" in response.headers.get("X-Data-Effects", "")


async def test_deleting_the_row_resolves_the_item(client, db, sample_user):
    row = await _row_question(db, sample_user.id)
    await db.commit()

    response = await client.delete(
        f"/api/finance/transactions/{row.id}", headers=_headers(sample_user.id)
    )
    assert response.status_code in (200, 204), response.text
    assert (await _resolved(db, sample_user.id, ("row", row.id))).status == "dismissed"

    # Restoring the row brings its question back to the bell.
    await service.restore_transaction(
        db, await service.get_transaction(db, sample_user.id, row.id, include_deleted=True)
    )
    assert ("row", row.id) in _keys(await _items(db, sample_user.id))


async def test_confirming_the_account_in_settings_resolves_its_item(client, db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    rows = [await _waiting_on_account(db, sample_user.id, card) for _ in range(2)]
    await db.commit()

    response = await client.patch(
        f"/api/finance/accounts/{card.id}",
        json={"name": "My HDFC card"},
        headers=_headers(sample_user.id),
    )
    assert response.status_code == 200, response.text
    assert (await _resolved(db, sample_user.id, ("account", card.id))).status == "approved"
    for row in rows:
        await db.refresh(row)
        assert row.status == "posted"


async def test_archiving_the_account_resolves_its_item(client, db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    await db.commit()

    response = await client.patch(
        f"/api/finance/accounts/{card.id}",
        json={"is_archived": True},
        headers=_headers(sample_user.id),
    )
    assert response.status_code == 200, response.text
    assert (await _resolved(db, sample_user.id, ("account", card.id))).status == "dismissed"
    assert await _items(db, sample_user.id) == []


async def test_archiving_resolves_the_item_and_raises_nothing_for_its_rows(db, sample_user):
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    assert len(await _items(db, sample_user.id)) == 1

    # Disowning is Archive in settings now; it takes the rows with it.
    await service.update_account(db, sample_user.id, card, {"is_archived": True})
    await db.commit()
    assert (await _resolved(db, sample_user.id, ("account", card.id))).status == "dismissed"
    assert await _items(db, sample_user.id) == []


async def test_a_pairing_style_soft_delete_resolves_the_item(db, sample_user):
    # Transfer pairing folds the credit leg away with soft_delete_transaction.
    row = await _row_question(db, sample_user.id)
    assert len(await _items(db, sample_user.id)) == 1
    await service.soft_delete_transaction(db, row)
    assert (await _resolved(db, sample_user.id, ("row", row.id))).status == "dismissed"


async def test_a_rule_reapply_reconciles_questions_that_went_away(db, sample_user):
    # A rule re-apply never changes status itself; it still re-syncs, so any
    # question settled outside the bell's sight (here: a raw write) resolves.
    stale = await _row_question(db, sample_user.id)
    teacher = await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 50000, "occurred_on": DAY, "counterparty": "Swiggy", "head": "Dining"},
    )
    assert len(await _items(db, sample_user.id)) == 1
    stale.status = "posted"  # bypasses the service on purpose
    await db.flush()

    await service.apply_rule_from_transaction(db, sample_user.id, teacher)
    assert (await _resolved(db, sample_user.id, ("row", stale.id))).status == "approved"


async def test_answering_one_of_an_accounts_rows_with_another_question_keeps_it(db, sample_user):
    # A waiting row with its own question asks that first; the account item stays.
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    own = await _row_question(db, sample_user.id)
    await service.update_transaction(db, sample_user.id, own, {"account_id": card.id})

    keys = _keys(await _items(db, sample_user.id))
    assert ("account", card.id) in keys and ("row", own.id) in keys


# --- the owner's "not now", approval, order -----------------------------------


async def test_an_item_the_owner_dismissed_is_not_raised_again(client, db, sample_user):
    row = await _row_question(db, sample_user.id)
    (item,) = await _items(db, sample_user.id)
    await db.commit()

    response = await client.post(
        f"/api/suggestions/{item.id}/dismiss", headers=_headers(sample_user.id)
    )
    assert response.status_code == 200, response.text
    await sync_review_bell(db, sample_user.id)
    await service.update_transaction(db, sample_user.id, row, {"note": "later"})
    assert await _items(db, sample_user.id) == []
    # The question itself still waits on Money.
    await db.refresh(row)
    assert row.status == "needs_review"


async def test_a_money_item_is_opened_never_approved(client, db, sample_user, monkeypatch):
    await _row_question(db, sample_user.id)
    (item,) = await _items(db, sample_user.id)
    await db.commit()

    rest = await client.post(
        f"/api/suggestions/{item.id}/approve", headers=_headers(sample_user.id)
    )
    assert rest.status_code == 409
    assert rest.json()["error"] == "opened_not_approved"
    android = await client.post(
        f"/api/conversation/pending-actions/{item.id}/approve",
        headers=_headers(sample_user.id),
    )
    assert android.status_code == 409
    assert android.json()["error"] == "opened_not_approved"
    await db.refresh(item)
    assert item.status == "pending"


async def test_money_items_sit_after_other_items_account_first(db, sample_user):
    await _row_question(db, sample_user.id)
    card = await _discovered_card(db, sample_user.id)
    await _waiting_on_account(db, sample_user.id, card)
    db.add(
        Suggestion(
            user_id=sample_user.id,
            type="task",
            body_text="Call amma",
            parsed_data={"title": "Call amma"},
        )
    )
    await db.commit()

    ordered = await suggestions_service.list_pending(db, sample_user.id)
    assert [(item.type, (item.parsed_data or {}).get("ref_type")) for item in ordered] == [
        ("task", None),
        (FINANCE_REVIEW, "account"),
        (FINANCE_REVIEW, "row"),
    ]


async def test_items_are_owner_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _row_question(db, other.id)

    assert await _items(db, sample_user.id) == []
    assert len(await _items(db, other.id)) == 1
    assert [s for s in await suggestions_service.list_pending(db, sample_user.id)] == []


# --- the capture path -----------------------------------------------------------


async def test_capture_staging_a_new_account_raises_its_bell_item(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "bell@example.com", "password": PASSWORD, "name": "Money"},
    )
    user_id = response.json()["user"]["id"]
    await _run(db, user_id, corpus.HDFC_NEFT_LOW_CONFIDENCE, own=False)

    waiting = list(
        (
            await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.status == "needs_review",
                )
            )
        ).scalars()
    )
    assert waiting
    items = await _items(db, user_id)
    assert items, "the staged rows' question reached the bell"
    assert len(items) <= MAX_MONEY_ITEMS
    assert {item.parsed_data["transaction_id"] for item in items} <= {row.id for row in waiting}


# --- one reconcile per transaction --------------------------------------------


async def test_a_transaction_reconciles_the_bell_once_however_many_rows(
    db, sample_user, monkeypatch
):
    from app.domains.finance import review_bell

    calls = []
    real = review_bell.sync_review_bell

    async def counting(session, user_id):
        calls.append(user_id)
        return await real(session, user_id)

    monkeypatch.setattr(review_bell, "sync_review_bell", counting)
    for offset in range(25):
        await _row_question(db, sample_user.id, amount=100000 + offset)
    await db.commit()

    assert calls == [sample_user.id]
    items = await _items(db, sample_user.id)
    assert len(items) == MAX_MONEY_ITEMS
    assert {item.parsed_data["queue_remaining"] for item in items} == {25 - MAX_MONEY_ITEMS}


async def test_a_note_only_edit_never_marks_the_bell(db, sample_user):
    row = await _row_question(db, sample_user.id)
    await _items(db, sample_user.id)

    await service.update_transaction(db, sample_user.id, row, {"note": "later"}, owner_edit=False)

    assert not db.info.get("pre_commit_hooks")


async def test_an_empty_patch_model_answer_is_dropped():
    from app.domains.finance.capture import processor
    from app.domains.finance.capture.extraction import EmailExtraction

    extraction = EmailExtraction(
        kind="transaction",
        review_options=[
            {"label": "Not mine", "patch": {}},
            {"label": "Fuel", "patch": {"direction": "expense"}},
        ],
    )
    kept = processor.review_options(extraction, processor.OwnerContext(), "debit")
    assert [option["label"] for option in kept] == ["Fuel"]
