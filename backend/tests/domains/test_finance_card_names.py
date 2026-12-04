"""#563: credit cards get their real names.

A card's own mail names it ("Your HDFC Bank - Regalia Gold Credit Card Statement"
→ "HDFC Regalia Gold") after the email pass; a card no mail names is asked about
once in the bell, answered in place by ``PATCH /api/finance/accounts/{id}``; a name
the owner chose is never overwritten.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.domains.finance import card_names, service
from app.domains.finance.capture import processor
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceCardStatement,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceTransaction
from app.domains.suggestions.models import Suggestion

# --- The subject reader (S1) ---------------------------------------------------


@pytest.mark.parametrize(
    ("subject", "institution", "name"),
    [
        (
            "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
            "HDFC Bank",
            "HDFC Regalia Gold",
        ),
        (
            "Your HDFC Bank - Swiggy HDFC Bank Credit Card Statement - May-2026",
            "HDFC Bank",
            "Swiggy HDFC",
        ),
        (
            "Update on NeuCoins Credit to Your Tata Neu Plus HDFC Bank Credit Card xx1308",
            "HDFC Bank",
            "Tata Neu Plus HDFC",
        ),
        (
            "Amazon Pay ICICI Bank Credit Card Statement for the period October 13, 2026 "
            "to November 12, 2026",
            "ICICI Bank",
            "Amazon Pay ICICI",
        ),
        # Without the account's bank, the bank named in the subject is used.
        (
            "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
            None,
            "HDFC Regalia Gold",
        ),
        # A multi-word bank the subject names by its first word: never twice.
        (
            "Kotak Royale Signature Credit Card Statement",
            "Kotak Mahindra Bank",
            "Kotak Royale Signature",
        ),
        ("IDFC Millennia Credit Card Statement", "IDFC FIRST Bank", "IDFC Millennia"),
    ],
)
def test_a_subject_that_names_the_product_names_the_card(subject, institution, name):
    assert card_names.name_from_subject(subject, institution) == name


@pytest.mark.parametrize(
    ("subject", "institution"),
    [
        ("Transaction alert for your ICICI Bank Credit Card", "ICICI Bank"),
        (
            "ICICI Bank Credit Card Statement for the period October 13, 2026 to November 12, 2026",
            "ICICI Bank",
        ),
        ("A payment was made using your Credit Card", "HDFC Bank"),
        ("Rs.120.00 debited via Credit Card **1308", "HDFC Bank"),
        ("Alert : Update on your HDFC Bank Credit Card", "HDFC Bank"),
        ("Payment received on your ICICI Bank Credit Card.", "ICICI Bank"),
        # Title Case alerts: the words before "Your" are the sentence, not a product.
        ("Payment Received On Your HDFC Bank Credit Card", "HDFC Bank"),
        ("Transaction Alert For Your HDFC Bank Credit Card", "HDFC Bank"),
        ("Statement For Credit Card Ending 1234", "HDFC Bank"),
        # Another bank's card mail never names this bank's card.
        ("ICICI Bank Credit Card Statement", "HDFC Bank"),
        ("Your account statement", "HDFC Bank"),
        ("", "HDFC Bank"),
        (None, "HDFC Bank"),
    ],
)
def test_a_subject_that_names_only_the_bank_names_nothing(subject, institution):
    assert card_names.name_from_subject(subject, institution) is None
    assert card_names.name_from_subject(subject) is None


# --- Helpers ---------------------------------------------------------------------


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _card(db, user_id, last4, *, bank="HDFC Bank", **extra):
    return await service.create_account(
        db,
        user_id,
        {
            "kind": "credit_card",
            "name": f"{bank} Credit Card",
            "institution": bank,
            "last4": last4,
            **extra,
        },
    )


async def _mail(db, user_id, subject, received_at):
    record = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id=f"msg-{uuid.uuid4()}",
        sender="alerts@hdfcbank.net",
        subject=subject,
        received_at=received_at,
        dkim_domain="hdfcbank.net",
        parse_state="extracted",  # already read: the pass makes no model call
    )
    db.add(record)
    await db.flush()
    return record


async def _statement(db, user_id, card, subject, received_at):
    record = await _mail(db, user_id, subject, received_at)
    db.add(
        FinanceCardStatement(
            user_id=user_id,
            source_record_id=record.id,
            issuer="hdfc",
            account_id=card.id,
            status="ok",
            received_at=received_at,
        )
    )
    await db.flush()


async def _alert_row(db, user_id, card, subject, received_at):
    """A spend on the card booked from an alert: the record sits behind the row."""
    record = await _mail(db, user_id, subject, received_at)
    row = FinanceTransaction(
        user_id=user_id,
        occurred_on=received_at.date(),
        amount_minor=12_000,
        my_share_minor=12_000,
        direction="expense",
        account_id=card.id,
        source="gmail",
        status="posted",
    )
    db.add(row)
    await db.flush()
    db.add(
        FinanceCaptureCandidate(
            user_id=user_id,
            source="gmail",
            source_record_id=record.id,
            status="auto_posted",
            kind="expense",
            transaction_id=row.id,
        )
    )
    await db.flush()


async def _items(db, user_id):
    rows = await db.execute(
        select(Suggestion)
        .where(Suggestion.user_id == user_id, Suggestion.type == "card_name")
        .order_by(Suggestion.created_at)
    )
    return list(rows.scalars().all())


async def _pending(db, user_id):
    return [item for item in await _items(db, user_id) if item.status == "pending"]


async def _pass(db, user_id):
    await processor.run_after_sync(db, user_id)
    await db.commit()


# --- AC1: mail names the card ----------------------------------------------------


async def test_a_statement_names_its_card_after_the_email_pass(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "9649")
    await _statement(
        db,
        uid,
        card,
        "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
        datetime(2026, 11, 20, 9),
    )
    await db.commit()

    await _pass(db, uid)

    await db.refresh(card)
    assert card.name == "HDFC Regalia Gold"
    assert card_names.label(card) == "HDFC Regalia Gold ••9649"
    assert await _pending(db, uid) == []
    accounts = await service.list_accounts(db, uid)
    assert [a.name for a in accounts] == ["HDFC Regalia Gold"]


async def test_an_alert_behind_a_cards_row_names_it_and_the_newest_naming_mail_wins(
    db, sample_user
):
    uid = sample_user.id
    card = await _card(db, uid, "1308")
    await _alert_row(
        db, uid, card, "Rs.120.00 debited via Credit Card **1308", datetime(2026, 12, 1, 9)
    )
    await _alert_row(
        db,
        uid,
        card,
        "Update on NeuCoins Credit to Your Tata Neu Plus HDFC Bank Credit Card xx1308",
        datetime(2026, 11, 28, 9),
    )
    await _statement(
        db,
        uid,
        card,
        "Your HDFC Bank - Tata Neu HDFC Bank Credit Card Statement - October-2026",
        datetime(2026, 10, 20, 9),
    )
    await db.commit()

    await _pass(db, uid)

    await db.refresh(card)
    assert card.name == "Tata Neu Plus HDFC"


async def test_another_cards_mail_never_names_this_card(db, sample_user):
    uid = sample_user.id
    named = await _card(db, uid, "9649")
    other = await _card(db, uid, "6148")
    await _statement(
        db,
        uid,
        named,
        "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
        datetime(2026, 11, 20, 9),
    )
    await db.commit()

    await _pass(db, uid)

    await db.refresh(other)
    assert other.name == "HDFC Bank Credit Card"


# --- AC2: the owner's name is kept ----------------------------------------------


async def test_a_card_the_owner_renamed_keeps_its_name_through_later_mail(db, client, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "9649")
    await db.commit()
    renamed = await client.patch(
        f"/api/finance/accounts/{card.id}", json={"name": "Travel card"}, headers=_headers(uid)
    )
    assert renamed.status_code == 200
    await _statement(
        db,
        uid,
        card,
        "Your HDFC Bank - Regalia Gold Credit Card Statement - December-2026",
        datetime(2026, 12, 20, 9),
    )
    await db.commit()

    await _pass(db, uid)

    await db.refresh(card)
    assert card.name == "Travel card"
    assert await _pending(db, uid) == []


# --- AC3: the bell asks, the PATCH answers ---------------------------------------


async def test_a_card_no_mail_names_is_asked_about_once_and_the_answer_resolves_it(
    db, client, sample_user
):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    await _alert_row(
        db,
        uid,
        card,
        "Transaction alert for your HDFC Bank Credit Card",
        datetime(2026, 12, 1, 9),
    )
    await db.commit()

    await _pass(db, uid)
    await _pass(db, uid)  # a second pass never stacks a second item

    [item] = await _items(db, uid)
    assert item.status == "pending"
    assert item.body_text == "What do you call HDFC Bank Credit Card ••6148?"
    assert item.parsed_data == {
        "account_id": card.id,
        "name": "HDFC Bank Credit Card",
        "last4": "6148",
        "institution": "HDFC Bank",
    }

    bell = await client.get("/api/suggestions", headers=_headers(uid))
    assert bell.status_code == 200
    assert item.id in {row["id"] for row in bell.json()}

    opened = await client.post(
        f"/api/conversation/suggestions/{item.id}/open", headers=_headers(uid)
    )
    assert opened.status_code == 409
    assert opened.json()["error"] == "answer_in_bell"
    approved = await client.post(f"/api/suggestions/{item.id}/approve", headers=_headers(uid))
    assert approved.status_code == 409

    answered = await client.patch(
        f"/api/finance/accounts/{card.id}", json={"name": "Millennia"}, headers=_headers(uid)
    )
    assert answered.status_code == 200
    assert answered.json()["name"] == "Millennia"

    await db.refresh(item)
    assert item.status == "approved"
    assert item.parsed_data["resolved_by"] == "system"
    await _pass(db, uid)
    assert await _pending(db, uid) == []


async def test_a_card_created_on_its_default_name_is_asked_about_at_once(db, client, sample_user):
    uid = sample_user.id
    created = await client.post(
        "/api/finance/accounts",
        json={
            "kind": "credit_card",
            "name": "HDFC Bank Credit Card",
            "institution": "HDFC Bank",
            "last4": "4411",
        },
        headers=_headers(uid),
    )
    assert created.status_code in (200, 201)
    [item] = await _pending(db, uid)
    assert item.body_text == "What do you call HDFC Bank Credit Card ••4411?"
    assert item.parsed_data["account_id"] == created.json()["id"]


# --- AC4: a dismissal sticks; mail resolves the item ----------------------------


async def test_a_dismissed_item_never_comes_back(db, client, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    await db.commit()
    await _pass(db, uid)
    [item] = await _pending(db, uid)

    dismissed = await client.post(f"/api/suggestions/{item.id}/dismiss", headers=_headers(uid))
    assert dismissed.status_code == 200

    await _pass(db, uid)
    await service.update_account(db, uid, card, {"balance_minor": 0})
    await db.commit()

    assert await _pending(db, uid) == []
    [only] = await _items(db, uid)
    assert only.status == "dismissed"


async def test_later_mail_that_names_the_card_resolves_its_item_without_an_answer(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    await db.commit()
    await _pass(db, uid)
    [item] = await _pending(db, uid)

    await _statement(
        db,
        uid,
        card,
        "Your HDFC Bank - Millennia Credit Card Statement - December-2026",
        datetime(2026, 12, 20, 9),
    )
    await db.commit()
    await _pass(db, uid)

    await db.refresh(card)
    await db.refresh(item)
    assert card.name == "HDFC Millennia"
    assert item.status == "approved"
    assert item.parsed_data["resolved_by"] == "system"


async def test_no_card_is_asked_about_while_statements_wait_to_be_read(db, sample_user):
    """A queued statement may still name the card (the 80 the #2 fix requeued
    attach a few per sync): ask only once the queue is read, never ask and then
    take the question back."""
    uid = sample_user.id
    record = await _mail(
        db,
        uid,
        "Your HDFC Bank - Millennia Credit Card Statement - December-2026",
        datetime(2026, 12, 20, 9),
    )
    statement = FinanceCardStatement(
        user_id=uid,
        source_record_id=record.id,
        issuer="hdfc",
        status="pending",
        received_at=datetime(2026, 12, 20, 9),
    )
    db.add(statement)
    card = await _card(db, uid, "6148")
    await db.commit()
    await _pass(db, uid)
    assert await _items(db, uid) == []

    # The statement is read and attached: it names the card, nothing was asked.
    statement.status = "ok"
    statement.account_id = card.id
    await db.commit()
    await _pass(db, uid)
    await db.refresh(card)
    assert card.name == "HDFC Millennia"
    assert await _items(db, uid) == []


async def test_another_banks_queued_statement_holds_no_question(db, sample_user):
    """Only a card's own (or its bank's unattached) queued statements hold its question."""
    uid = sample_user.id
    record = FinanceSourceRecord(
        user_id=uid,
        source="gmail",
        external_message_id=f"msg-{uuid.uuid4()}",
        sender="credit_cards@icicibank.com",
        subject="ICICI Bank Credit Card Statement",
        received_at=datetime(2026, 12, 20, 9),
        dkim_domain="icicibank.com",
        parse_state="extracted",
    )
    db.add(record)
    await db.flush()
    db.add(
        FinanceCardStatement(
            user_id=uid,
            source_record_id=record.id,
            issuer="icici",
            status="pending",
            received_at=datetime(2026, 12, 20, 9),
        )
    )
    await _card(db, uid, "6148")  # HDFC
    await db.commit()
    await _pass(db, uid)
    assert len(await _pending(db, uid)) == 1


async def test_confirming_a_card_its_mail_names_names_it_without_asking(db, client, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "9649", discovered=True)
    await _statement(
        db,
        uid,
        card,
        "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
        datetime(2026, 11, 12, 9),
    )
    await db.commit()
    response = await client.patch(
        f"/api/finance/accounts/{card.id}", json={"discovered": False}, headers=_headers(uid)
    )
    assert response.status_code == 200, response.text
    await db.refresh(card)
    assert card.name == "HDFC Regalia Gold"
    assert await _items(db, uid) == []


# --- AC6: archived and discovered cards are never asked about --------------------


async def test_archived_and_discovered_cards_raise_no_item(db, sample_user):
    uid = sample_user.id
    archived = await _card(db, uid, "1111")
    await service.update_account(db, uid, archived, {"is_archived": True})
    await _card(db, uid, "2222", discovered=True)
    await db.commit()

    await _pass(db, uid)

    # The archived card's item (raised when it was created) resolved itself.
    assert await _pending(db, uid) == []
    assert {item.status for item in await _items(db, uid)} <= {"approved"}


async def test_archiving_a_card_resolves_its_item_and_a_discovered_card_is_not_named(
    db, sample_user
):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    discovered = await _card(db, uid, "3333", discovered=True)
    await _statement(
        db,
        uid,
        discovered,
        "Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
        datetime(2026, 11, 20, 9),
    )
    await db.commit()
    await _pass(db, uid)
    [item] = await _pending(db, uid)
    assert item.parsed_data["account_id"] == card.id

    await service.update_account(db, uid, card, {"is_archived": True})
    await db.commit()

    await db.refresh(item)
    await db.refresh(discovered)
    assert item.status == "approved"
    assert discovered.name == "HDFC Bank Credit Card"


async def test_an_account_that_is_not_a_card_is_never_asked_about(db, sample_user):
    uid = sample_user.id
    await service.create_account(
        db,
        uid,
        {"kind": "bank", "name": "HDFC Bank", "institution": "HDFC Bank", "last4": "0001"},
    )
    await db.commit()
    await _pass(db, uid)
    assert await _items(db, uid) == []
