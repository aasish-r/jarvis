"""Amazon Pay review fixes (#544): payment vs cashback vs top-up wording, the owner's
own "Amazon Pay" wallet, and two payments of the same amount."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import gmail_service
from app.domains.finance.capture.gmail_service import SyncReport
from app.domains.finance.capture.models import FinanceGmailConnection
from app.domains.finance.capture.verify import wallet_flow
from tests.domains import finance_amazon_pay_fixtures as fx
from tests.domains.test_finance_amazon_pay import _card, _live_rows, _run, _spent, _wallet

W = "Amazon Pay"


@pytest.mark.parametrize(
    ("body", "flow"),
    [
        (fx.IRCTC_PAYMENT_TEXT, "debit"),
        (
            "Your payment of ₹488.31 to IRCTC was successful. ₹10 cashback will be credited "
            "to your Amazon Pay balance.",
            "debit",
        ),
        (
            "Your payment of ₹488.31 to IRCTC was successful. You will get ₹10 cashback "
            "in your Amazon Pay balance.",
            "debit",
        ),
        ("Your payment of ₹500 to add money to your Amazon Pay balance was successful.", None),
        ("₹500 has been added to your Amazon Pay balance.", None),
        ("Your top-up of ₹500 was successful.", None),
        ("A refund of ₹488.31 has been credited to your Amazon Pay balance.", "credit"),
        ("₹25 cashback has been added to your Amazon Pay balance.", "credit"),
        ("A refund of ₹488.31 has been credited to your HDFC card.", None),
    ],
    ids=[
        "payment",
        "payment-with-cashback-credited",
        "payment-with-cashback-no-verb",
        "add-money-payment",
        "added-to-balance",
        "top-up",
        "refund",
        "cashback",
        "refund-elsewhere",
    ],
)
def test_wallet_flow_reads_payments_money_back_and_top_ups(body, flow):
    assert wallet_flow(W, body) == flow


async def test_the_owners_own_amazon_pay_wallet_is_used_not_duplicated(db, sample_user):
    uid = sample_user.id
    mine = await finance_service.create_account(
        db, uid, {"name": "Amazon Pay", "kind": "wallet", "balance_minor": 100_000}
    )
    await db.commit()

    await _run(db, uid, fx.irctc_payment())

    [row] = await _live_rows(db, uid)
    assert row.account_id == mine.id
    wallets = [
        account
        for account in await finance_service.list_accounts(db, uid)
        if account.kind == "wallet"
    ]
    assert [w.id for w in wallets] == [mine.id]


def _second_irctc_payment() -> fx.Mail:
    """Another ₹488.31 IRCTC ticket the same morning, paid from the balance."""
    first = fx.irctc_payment()
    return replace(
        first,
        id="amazonpay-irctc-23nov-2",
        subject=f"{fx.IRCTC_SUBJECT} - 2",
        received=first.received + timedelta(minutes=20),
        body=first.body.replace("P04-8723952-0919960", "P04-1111111-2222222"),
        llm={**first.llm, "reference_id": "P04-1111111-2222222"},
    )


async def test_two_same_amount_payments_never_collapse_into_one_card_row(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid)
    card_mail, by_card, by_balance = fx.card_at_irctc(), fx.irctc_payment(), _second_irctc_payment()

    await _run(db, uid, card_mail)
    await _run(db, uid, by_card)  # its Amazon mail joins the card row
    await _run(db, uid, by_balance)  # the card row already has its Amazon mail

    rows = await _live_rows(db, uid)
    assert sorted(row.account_id == card.id for row in rows) == [False, True]
    wallet = await _wallet(db, uid)
    assert {row.account_id for row in rows} == {card.id, wallet.id}
    assert await _spent(db, uid) == 2 * 48_831


async def test_the_re_read_keeps_the_main_syncs_retry_counts(db, sample_user):
    uid = sample_user.id
    conn = FinanceGmailConnection(
        user_id=uid,
        email="owner@example.com",
        status="active",
        refresh_token_encrypted=b"x",
        fetch_retries=json.dumps({"main-1": 1}),
    )

    report = SyncReport(status="synced")
    await gmail_service._settle_failed(
        db, conn, uid, ["apay-1"], report, scope=gmail_service._AMAZON_PAY_SCOPE
    )
    assert json.loads(conn.fetch_retries) == {"main-1": 1, "apay:apay-1": 1}

    await gmail_service._settle_failed(db, conn, uid, ["main-1"], report)
    assert json.loads(conn.fetch_retries) == {"main-1": 2, "apay:apay-1": 1}

    await gmail_service._settle_failed(db, conn, uid, [], report)
    assert json.loads(conn.fetch_retries) == {"apay:apay-1": 1}


async def test_the_re_read_waits_while_a_sync_runs(db, sample_user, monkeypatch):
    calls = []

    async def fake(*args, **kwargs):
        calls.append(1)

    monkeypatch.setattr(gmail_service, "_reread_amazon_pay", fake)
    gmail_service._in_flight.add(sample_user.id)
    try:
        await gmail_service.reread_amazon_pay(db, sample_user.id)
    finally:
        gmail_service._in_flight.discard(sample_user.id)
    assert calls == []
    await gmail_service.reread_amazon_pay(db, sample_user.id)
    assert calls == [1]
