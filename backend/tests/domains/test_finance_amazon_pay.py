"""Amazon Pay mail books on the Amazon Pay wallet; one row when a card also reports it (#544).

Every case stores mail exactly as the Gmail sync does (``evidence.store_email``) and
runs the real extraction pass (``processor.process_pending``) with the model stubbed
(``FakeLLM``), then reads the ledger: rows, accounts, evidence and Spent.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance import wallets
from app.domains.finance.capture import (
    accounts,
    amazon_pay,
    evidence,
    gmail_client,
    processor,
    requeue,
)
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from app.domains.finance.capture.trust import sender_class, wallet_signer
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from tests.domains import finance_amazon_pay_fixtures as fx

AMOUNT = 48_831
UNMATCHED = "From your Amazon Pay balance — no bank or card charge matched this payment."


async def _card(db, user_id) -> FinanceAccount:
    """The owner's confirmed HDFC credit card ending 2210."""
    return await finance_service.create_account(
        db,
        user_id,
        {
            "name": accounts.account_name("HDFC Bank", "credit_card"),
            "kind": "credit_card",
            "institution": "HDFC Bank",
            "last4": fx.CARD_LAST4,
        },
    )


async def _run(db, user_id, *mails, llm=None):
    for mail in mails:
        await evidence.store_email(
            db,
            user_id,
            gmail_client.FetchedEmail(
                message_id=mail.id,
                sender=mail.sender,
                subject=mail.subject,
                received_at=mail.received,
                body_text=mail.body,
                dkim_domain=mail.dkim,
            ),
        )
    await db.commit()
    return await processor.process_pending(db, user_id, llm=llm or fx.FakeLLM(*mails))


async def _live_rows(db, user_id) -> list[FinanceTransaction]:
    result = await db.execute(
        select(FinanceTransaction)
        .where(FinanceTransaction.user_id == user_id, FinanceTransaction.deleted_at.is_(None))
        .order_by(FinanceTransaction.created_at)
    )
    return list(result.scalars().all())


async def _record(db, user_id, mail_id) -> FinanceSourceRecord:
    return (
        await db.execute(
            select(FinanceSourceRecord)
            .where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == mail_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def _candidate(db, user_id, record_id) -> FinanceCaptureCandidate | None:
    return (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.source_record_id == record_id,
            )
        )
    ).scalar_one_or_none()


async def _wallet(db, user_id) -> FinanceAccount | None:
    return (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet"
            )
        )
    ).scalar_one_or_none()


async def _spent(db, user_id) -> int:
    _, net = await finance_service.transaction_summary(db, user_id)
    return net


async def _evidence_summaries(db, user_id, row) -> dict[str, str | None]:
    items = await finance_service.transaction_evidence(db, user_id, row)
    return {item.subject: item.summary for item in items}


# --- AC1 / AC9: a balance payment with no charge books on the wallet ------------


@pytest.mark.parametrize("html", [False, True], ids=["plain", "html"])
async def test_an_unmatched_payment_books_on_the_amazon_pay_wallet(db, sample_user, html):
    uid = sample_user.id
    await _card(db, uid)
    mail = fx.irctc_payment(html=html)

    report = await _run(db, uid, mail)

    assert report.failed == 0
    assert report.by_status == {"posted": 1}
    wallet = await _wallet(db, uid)
    # Created on first use, with no question and no invented balance.
    assert wallet is not None
    assert (wallet.name, wallet.institution, wallet.last4) == ("Amazon Pay", "Amazon Pay", None)
    assert wallet.discovered is False
    assert wallet.balance_as_of is None
    [row] = await _live_rows(db, uid)
    assert row.account_id == wallet.id
    assert (row.direction, row.status, row.amount_minor) == ("expense", "posted", AMOUNT)
    assert row.merchant == "IRCTC APP."
    assert "IRCTC" in (row.title or "")
    assert await _spent(db, uid) == AMOUNT
    # AC9: the opened row says why it is on Amazon Pay.
    assert await _evidence_summaries(db, uid, row) == {fx.IRCTC_SUBJECT: UNMATCHED}
    # The wallet read sees it; its balance stays unknown until the owner states one.
    [balance] = (await wallets.current_balances(db, uid, [wallet])).values()
    assert balance is None


async def test_a_title_comes_from_the_merchant_when_the_model_gives_none(db, sample_user):
    uid = sample_user.id
    mail = fx.irctc_payment()
    mail.llm.pop("title")

    await _run(db, uid, mail)

    [row] = await _live_rows(db, uid)
    assert row.title == "IRCTC APP."


async def test_the_same_mail_twice_is_one_row_on_one_wallet(db, sample_user):
    uid = sample_user.id
    first = fx.irctc_payment()
    again = fx.irctc_payment(mail_id="amazonpay-irctc-23nov-resent")

    await _run(db, uid, first)
    await _run(db, uid, again, llm=fx.FakeLLM(again))

    [row] = await _live_rows(db, uid)
    assert row.amount_minor == AMOUNT
    assert (
        len(
            (
                await db.execute(
                    select(FinanceAccount).where(
                        FinanceAccount.user_id == uid, FinanceAccount.kind == "wallet"
                    )
                )
            )
            .scalars()
            .all()
        )
        == 1
    )
    assert await _spent(db, uid) == AMOUNT


# --- AC2: a card charge that names Amazon Pay or the merchant is the same payment --


@pytest.mark.parametrize("charge", [fx.card_at_amazon_pay, fx.card_at_irctc], ids=["apay", "irctc"])
async def test_card_first_then_amazon_mail_is_one_row_on_the_card(db, sample_user, charge):
    uid = sample_user.id
    card = await _card(db, uid)
    card_mail, amazon_mail = charge(), fx.irctc_payment()

    await _run(db, uid, card_mail)
    report = await _run(db, uid, amazon_mail)

    assert report.by_status == {"merged": 1}
    [row] = await _live_rows(db, uid)
    assert row.account_id == card.id
    assert row.status == "posted"
    assert await _spent(db, uid) == AMOUNT
    summaries = await _evidence_summaries(db, uid, row)
    assert set(summaries) == {card_mail.subject, amazon_mail.subject}
    assert summaries[amazon_mail.subject] != UNMATCHED
    assert "Amazon Pay" in summaries[amazon_mail.subject]


@pytest.mark.parametrize("charge", [fx.card_at_amazon_pay, fx.card_at_irctc], ids=["apay", "irctc"])
async def test_amazon_mail_first_then_card_folds_onto_the_card(db, sample_user, charge):
    uid = sample_user.id
    card = await _card(db, uid)
    amazon_mail, card_mail = fx.irctc_payment(), charge()

    await _run(db, uid, amazon_mail)
    [wallet_row] = await _live_rows(db, uid)
    report = await _run(db, uid, card_mail)

    assert report.by_status == {"merged": 1}
    [row] = await _live_rows(db, uid)
    assert row.id == wallet_row.id
    assert row.account_id == card.id  # the card wins
    assert row.status == "posted"
    assert row.merchant == "IRCTC APP."
    assert await _spent(db, uid) == AMOUNT
    summaries = await _evidence_summaries(db, uid, row)
    assert set(summaries) == {card_mail.subject, amazon_mail.subject}
    assert summaries[amazon_mail.subject] != UNMATCHED  # a charge matched it now
    wallet = await _wallet(db, uid)
    [balance] = (await wallets.current_balances(db, uid, [wallet])).values()
    assert balance is None


# --- AC3: the same amount with nothing that tells them apart asks, never merges ---


async def test_card_first_without_a_name_match_asks_on_the_amazon_row(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid)

    await _run(db, uid, fx.card_via_gateway())
    report = await _run(db, uid, fx.irctc_payment())

    assert report.by_status == {"staged": 1}
    rows = await _live_rows(db, uid)
    [card_row] = [row for row in rows if row.account_id == card.id]
    [wallet_row] = [row for row in rows if row.account_id != card.id]
    assert card_row.status == "posted"
    assert wallet_row.account_id == (await _wallet(db, uid)).id
    assert wallet_row.status == "needs_review"
    candidate = await _candidate(db, uid, (await _record(db, uid, "amazonpay-irctc-23nov")).id)
    assert candidate.review_reasons[0] == "possible_duplicate"
    assert await _spent(db, uid) == AMOUNT  # the question counts nowhere yet


async def test_amazon_first_without_a_name_match_asks_on_the_card_row(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid)

    await _run(db, uid, fx.irctc_payment())
    report = await _run(db, uid, fx.card_via_gateway())

    assert report.by_status == {"staged": 1}
    rows = await _live_rows(db, uid)
    [card_row] = [row for row in rows if row.account_id == card.id]
    [wallet_row] = [row for row in rows if row.account_id != card.id]
    assert wallet_row.status == "posted"
    assert card_row.status == "needs_review"
    candidate = await _candidate(db, uid, (await _record(db, uid, "hdfc-cc-payu")).id)
    assert candidate.review_reasons[0] == "possible_duplicate"
    assert await _spent(db, uid) == AMOUNT


@pytest.mark.parametrize("amazon_first", [True, False], ids=["amazon-first", "card-first"])
async def test_a_charge_at_another_named_payee_is_another_payment(db, sample_user, amazon_first):
    uid = sample_user.id
    await _card(db, uid)
    mails = [fx.irctc_payment(), fx.card_at_another_payee()]
    if not amazon_first:
        mails.reverse()

    await _run(db, uid, mails[0])
    report = await _run(db, uid, mails[1])

    assert report.by_status == {"posted": 1}
    rows = await _live_rows(db, uid)
    assert len(rows) == 2 and {row.status for row in rows} == {"posted"}
    assert await _spent(db, uid) == 2 * AMOUNT


async def test_requeue_posts_a_charge_left_asking_about_another_payee(db, sample_user, monkeypatch):
    """Rows booked before the fix waited on "a separate payment?"; requeue-v6 posts them."""
    uid = sample_user.id
    await _card(db, uid)
    await _run(db, uid, fx.irctc_payment())
    with monkeypatch.context() as patched:
        patched.setattr(amazon_pay, "tells_apart", lambda *_: False)  # the old matcher
        await _run(db, uid, fx.card_at_another_payee())
    waiting = [row for row in await _live_rows(db, uid) if row.status == "needs_review"]
    assert len(waiting) == 1
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == uid,
                FinanceImportCursor.source == requeue.REQUEUE_SOURCE,
            )
        )
    ).scalar_one()
    marker.watermark = "requeue-v5"
    await db.commit()

    await requeue.requeue_once(db, uid)
    db.expire_all()

    rows = await _live_rows(db, uid)
    assert len(rows) == 2 and {row.status for row in rows} == {"posted"}
    assert await _spent(db, uid) == 2 * AMOUNT


def test_only_a_payee_name_of_its_own_tells_two_payments_apart():
    assert amazon_pay.tells_apart(["irctc"], ["MAX HEALTHCARE INST"])
    assert not amazon_pay.tells_apart(["IRCTC APP."], ["IRCTC WEB"])  # same payee
    assert not amazon_pay.tells_apart(["irctc"], ["PAYU PAYMENTS PRIVATE LIMITED"])
    assert not amazon_pay.tells_apart(["irctc"], ["WWW AMAZON IN"])  # Amazon's descriptor
    assert not amazon_pay.tells_apart(["irctc"], ["Q8823150@ybl"])  # a code, not a name
    assert not amazon_pay.tells_apart(["irctc"], [None, ""])


async def test_a_charge_two_days_away_is_another_payment(db, sample_user):
    uid = sample_user.id
    await _card(db, uid)
    far = fx.card_charge(
        merchant="AMAZON PAY INDIA",
        subject="Card alert two days on",
        mail_id="hdfc-cc-later",
        day="25-11-2026",
        received=datetime(2026, 11, 25, 6, 0),
    )
    far.llm["occurred_on"] = "2026-11-25"

    await _run(db, uid, fx.irctc_payment())
    report = await _run(db, uid, far)

    assert report.by_status == {"posted": 1}
    assert len(await _live_rows(db, uid)) == 2


# --- AC6: money back into the balance is a refund on the wallet ------------------


async def test_a_refund_to_the_balance_books_a_refund_on_the_wallet(db, sample_user):
    uid = sample_user.id
    await _run(db, uid, fx.irctc_payment())
    wallet = await _wallet(db, uid)
    # The owner states a balance before the refund arrives.
    await finance_service.update_account(
        db,
        uid,
        wallet,
        {"balance_minor": 100_000, "balance_as_of": datetime(2026, 11, 23, 12, 0)},
    )
    await db.commit()
    [before] = (await wallets.current_balances(db, uid, [wallet])).values()

    report = await _run(db, uid, fx.balance_refund())

    assert report.by_status == {"posted": 1}
    [refund] = [row for row in await _live_rows(db, uid) if row.direction != "expense"]
    assert (refund.direction, refund.status, refund.account_id) == ("refund", "posted", wallet.id)
    assert refund.amount_minor == AMOUNT
    assert refund.cashback is False
    assert await _spent(db, uid) == 0
    [balance] = (await wallets.current_balances(db, uid, [wallet])).values()
    assert balance == before + AMOUNT  # the refund raises the stated balance


async def test_cashback_to_the_balance_is_a_cashback_refund_on_the_wallet(db, sample_user):
    uid = sample_user.id

    report = await _run(db, uid, fx.balance_cashback())

    assert report.by_status == {"posted": 1}
    [row] = await _live_rows(db, uid)
    wallet = await _wallet(db, uid)
    assert (row.direction, row.account_id, row.amount_minor) == ("refund", wallet.id, 2_500)
    assert row.cashback is True
    assert row.head_id is None


# --- Trust: the wallet's signer moves its own balance only -----------------------


def test_only_amazon_pay_signs_for_the_wallet():
    assert wallet_signer("amazonpay.in") == "Amazon Pay"
    assert wallet_signer("mail.amazonpay.in") == "Amazon Pay"
    assert wallet_signer("amazon.in") is None
    assert wallet_signer("amazonpay.in.evil.com") is None
    assert wallet_signer("hdfcbank.bank.in") is None
    # It is still no bank: nothing it says books on a bank or card account.
    assert sender_class("amazonpay.in") == "merchant"


async def test_a_mail_naming_a_card_never_books_and_never_touches_the_card(db, sample_user):
    uid = sample_user.id
    await _card(db, uid)

    report = await _run(db, uid, fx.card_payment_mail())

    assert report.failed == 0
    assert await _live_rows(db, uid) == []
    assert await _wallet(db, uid) is None


@pytest.mark.parametrize("mail", [fx.failed_payment, fx.spoofed_payment], ids=["failed", "spoof"])
async def test_a_failed_or_unsigned_payment_never_books(db, sample_user, mail):
    uid = sample_user.id

    report = await _run(db, uid, mail())

    assert report.failed == 0
    assert await _live_rows(db, uid) == []
    assert await _wallet(db, uid) is None


async def test_a_failed_body_the_model_calls_an_alert_stays_evidence(db, sample_user):
    uid = sample_user.id
    mail = fx.failed_payment()
    mail.llm["kind"] = "bank_alert"

    report = await _run(db, uid, mail)

    assert report.by_status == {"evidence": 1}
    assert await _live_rows(db, uid) == []


async def test_an_unproven_amount_stays_evidence(db, sample_user):
    uid = sample_user.id
    mail = fx.irctc_payment()
    mail.llm["amount"] = "₹4,883.10"

    report = await _run(db, uid, mail)

    assert report.by_status == {"evidence": 1}
    assert await _live_rows(db, uid) == []


async def test_an_owner_wallet_without_an_institution_is_never_taken_for_amazon_pay(
    db, sample_user
):
    uid = sample_user.id
    other = await finance_service.create_account(db, uid, {"name": "Paytm", "kind": "wallet"})
    await db.commit()

    await _run(db, uid, fx.irctc_payment())

    [row] = await _live_rows(db, uid)
    assert row.account_id != other.id
    assert (await db.get(FinanceAccount, row.account_id)).name == amazon_pay.WALLET
