"""A debit card is its bank account; cash is Spent; different balances never merge (#566).

HDFC ••2314 was stored as a credit card, but every one of its mails says "HDFC Bank
Debit Card ending 2314": it is the debit card on the savings account, and the balance
each mail states is that account's. Verification booked every ``card_alert`` on a
credit card (the account kind came from the mail kind, not from the bank's words),
ATM cash waited on "spending or money moved?", and the two 6 Mar withdrawals of
₹10,000 merged into one row though each stated a different balance afterwards.

All bodies are SYNTHETIC, modelled on HDFC's and ICICI's alerts; digits, places and
balances are fakes.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import debit_card_repair, pipeline, verify
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
)
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run

HDFC = "hdfcbank.bank.in"
ICICI = "icici.bank.in"
HDFC_SENDER = "HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>"
NOW = datetime(2026, 11, 14, 6, 0)


def _email(id, subject, body, *, dkim=HDFC, sender=HDFC_SENDER, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender=sender,
        subject=subject,
        dkim=dkim,
        received=NOW,
        body=body,
        llm=corpus._alert(
            **{
                "kind": "card_alert",
                "institution": "HDFC Bank",
                "account_last4": "2314",
                "occurred_on": "2026-11-14",
                **llm,
            }
        ),
    )


def _assess(email: corpus.Email) -> verify.Assessment:
    return verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=email.body,
        dkim_domain=email.dkim,
        received_at=email.received,
        subject=email.subject,
    )


def _atm(n: int, amount: str, balance: str, *, day="02-01-2026", at="18:18:50", **llm):
    return _email(
        f"hdfc-atm-{n}",
        f"View: Account update for your HDFC Bank A/c ({n})",
        "Dear Card Holder, Thank you for using your HDFC Bank Debit Card ending 2314 for ATM "
        f"withdrawal for Rs {amount} in VISAKHAPATNAM at YELAMANCHILI on {day} {at}. After the "
        f"above transaction, the total available balance on your card is Rs {balance}. For more "
        "details on this transaction please visit Netbanking-Login here - Accounts. Not you? "
        "Please sms BLOCK DEBIT CARD 2314 to 7308080808",
        amount=f"Rs {amount}",
        available_balance=f"Rs {balance}",
        occurred_on=llm.pop("occurred_on", "2026-01-02"),
        occurred_at_text=f"{day} {at}",
        merchant="YELAMANCHILI",
        **llm,
    )


ATM = _atm(1, "2800.00", "53525.12", day="02-01-2026", occurred_on="2026-01-02")
ATM_A = _atm(2, "10000.00", "110819.76", day="06-03-2026", at="10:17:09", occurred_on="2026-03-06")
ATM_B = _atm(3, "10000.00", "100819.76", day="06-03-2026", at="10:18:17", occurred_on="2026-03-06")
ATM_A_REPEAT = _atm(
    4, "10000.00", "110819.76", day="06-03-2026", at="10:17:09", occurred_on="2026-03-06"
)
ATM_NO_BALANCE_A = _email(
    "hdfc-atm-nb-1",
    "View: Account update for your HDFC Bank A/c (nb1)",
    "Dear Card Holder, Thank you for using your HDFC Bank Debit Card ending 2314 for ATM "
    "withdrawal for Rs 5000.00 in HYDERABAD at KUKATPALLY on 07-03-2026 09:00:00.",
    amount="Rs 5000.00",
    occurred_on="2026-03-07",
    merchant="KUKATPALLY",
)
ATM_NO_BALANCE_B = _email(
    "hdfc-atm-nb-2",
    "View: Account update for your HDFC Bank A/c (nb2)",
    "Dear Card Holder, Thank you for using your HDFC Bank Debit Card ending 2314 for ATM "
    "withdrawal for Rs 5000.00 in HYDERABAD at KUKATPALLY on 07-03-2026 09:00:00.",
    amount="Rs 5000.00",
    occurred_on="2026-03-07",
    merchant="KUKATPALLY",
)
PURCHASE = _email(
    "hdfc-debit-purchase",
    "Rs.3040.00 debited via Debit Card **2314",
    "Dear Customer, Greetings from HDFC Bank! Rs.3040.00 is debited from your HDFC Bank Debit "
    "Card ending 2314 at RRR LIQUOR MART on 31 Oct, 2026 at 15:55:18. For more details on this "
    "transaction, please log in to NetBanking -> Accounts. If you did not authorize this "
    "transaction, please report it immediately ...",
    amount="Rs.3040.00",
    merchant="RRR LIQUOR MART",
    occurred_on="2026-10-31",
)
CREDIT_CARD_CHARGE = _email(
    "hdfc-credit-charge",
    "Rs.612.89 debited via Credit Card **1308",
    "Dear Customer, Rs.612.89 is debited from your HDFC Bank Credit Card ending 1308 towards "
    "BIGBASKET on 14 Nov, 2026 at 10:02:11.",
    account_last4="1308",
    amount="Rs.612.89",
    merchant="BIGBASKET",
)
ICICI_CASH = _email(
    "icici-cash-wdl",
    "Transaction alert for your ICICI Bank Account",
    "Dear Customer, Your ICICI Bank Account XX0421 has been debited with INR 4,000.00 on "
    "14-Nov-26. Info: NFS*CASH WDL*43. The Available Balance in your Account is INR 21,250.00.",
    dkim=ICICI,
    sender="ICICI Bank <credit_cards@icicibank.com>",
    kind="bank_alert",
    institution="ICICI Bank",
    account_last4="0421",
    amount="INR 4,000.00",
    counterparty="NFS*CASH WDL*43",
    transaction_type="transfer",
    confidence=0.6,
    tags=["transfer"],
)


async def _bank(db, user_id, *, last4="9556", institution="HDFC Bank", name=None):
    account = await finance_service.create_account(
        db,
        user_id,
        {"name": name or institution, "kind": "bank", "institution": institution, "last4": last4},
    )
    await db.commit()
    return account


async def _all_accounts(db, user_id):
    return await finance_service.list_accounts(db, user_id, include_archived=True)


# --- A debit card is its bank account ------------------------------------------------


@pytest.mark.parametrize("email", [ATM, PURCHASE], ids=lambda email: email.id)
def test_a_debit_card_alert_is_a_bank_movement_with_no_account_digits(email):
    assessment = _assess(email)
    assert assessment.account_kind == "bank"
    assert assessment.account_last4 is None  # the card's digits name no account
    assert assessment.sender_account_ok


def test_a_real_credit_card_alert_stays_on_the_card():
    assessment = _assess(CREDIT_CARD_CHARGE)
    assert (assessment.account_kind, assessment.account_last4) == ("credit_card", "1308")


@pytest.mark.parametrize("email", [ATM, PURCHASE], ids=lambda email: email.id)
async def test_a_debit_card_alert_posts_on_the_one_confirmed_bank_account(db, sample_user, email):
    bank = await _bank(db, sample_user.id)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "posted" and row.direction == "expense"
    assert row.account_id == bank.id
    assert [a.kind for a in await _all_accounts(db, sample_user.id)] == ["bank"]  # no card made


async def test_two_confirmed_bank_accounts_ask_which_account(db, sample_user):
    first = await _bank(db, sample_user.id, last4="9556")
    second = await _bank(db, sample_user.id, last4="1111")
    await _run(db, sample_user.id, ATM, llm=corpus.RecordedLLM([ATM]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review" and row.account_id is None
    assert row.review_question.startswith("Which account")
    offered = {option["patch"]["account_id"] for option in row.review_options}
    assert offered == {first.id, second.id}
    assert [a.kind for a in await _all_accounts(db, sample_user.id)] == ["bank", "bank"]


async def test_no_bank_account_asks_and_never_makes_a_card(db, sample_user):
    await _run(db, sample_user.id, ATM, llm=corpus.RecordedLLM([ATM]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review"
    assert await _all_accounts(db, sample_user.id) == []


async def test_a_credit_card_charge_still_books_on_the_card(db, sample_user):
    await _run(db, sample_user.id, CREDIT_CARD_CHARGE, llm=corpus.RecordedLLM([CREDIT_CARD_CHARGE]))
    (row,) = await _rows(db, sample_user.id)
    (card,) = await _all_accounts(db, sample_user.id)
    assert card.kind == "credit_card" and row.account_id == card.id
    assert row.status == "posted"


# --- Cash is Spent -------------------------------------------------------------------


async def test_an_icici_cash_withdrawal_posts_as_an_expense_with_no_type_question(db, sample_user):
    await _bank(db, sample_user.id, last4="0421", institution="ICICI Bank")
    await _run(db, sample_user.id, ICICI_CASH, llm=corpus.RecordedLLM([ICICI_CASH]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "posted"
    assert row.direction == "expense"
    assert row.amount_minor == 400000


# --- Different stated balances never merge --------------------------------------------


async def test_two_withdrawals_with_different_balances_are_two_rows(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_B]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    rows = await _rows(db, sample_user.id)
    assert [(row.amount_minor, row.status) for row in rows] == [(1000000, "posted")] * 2


async def test_the_same_alert_twice_with_one_balance_still_merges(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_A_REPEAT]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    assert len(await _rows(db, sample_user.id)) == 1


async def test_two_same_amount_alerts_without_balances_still_merge(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_NO_BALANCE_A, ATM_NO_BALANCE_B]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    assert len(await _rows(db, sample_user.id)) == 1


# --- The one-time repair ---------------------------------------------------------------


async def _marker(db, user_id):
    return (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == user_id,
                FinanceImportCursor.source == debit_card_repair.SOURCE,
            )
        )
    ).scalar_one_or_none()


async def _fake_card_state(db, user_id, bank, *, edited_first=False):
    """What the old code left behind: the rows on a credit card ••2314, and the second
    6 Mar withdrawal merged into the first."""
    emails = [ATM, ATM_A, ATM_B, PURCHASE]
    await _run(db, user_id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    card = await finance_service.create_account(
        db,
        user_id,
        {
            "name": "HDFC Bank Credit Card",
            "kind": "credit_card",
            "institution": "HDFC Bank",
            "last4": "2314",
        },
    )
    rows = await _rows(db, user_id)
    by_ref = {row.external_ref: row for row in rows}
    lost = by_ref[ATM_B.id]
    kept = by_ref[ATM_A.id]
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.transaction_id == lost.id)
        )
    ).scalar_one()
    candidate.status = pipeline.MERGED
    candidate.transaction_id = kept.id
    lost.deleted_at = datetime(2026, 11, 20)
    lost.external_ref = None
    for row in rows:
        if row.id != lost.id:
            row.account_id = card.id
    for each in (await db.execute(select(FinanceCaptureCandidate))).scalars():
        each.account_id = card.id
    if edited_first:
        by_ref[ATM.id].user_edited = True
    await db.commit()
    return card, candidate


async def test_the_repair_moves_the_card_rows_rebooks_the_lost_withdrawal_and_archives_the_card(
    db, sample_user
):
    bank = await _bank(db, sample_user.id)
    card, merged = await _fake_card_state(db, sample_user.id, bank)

    await debit_card_repair.run_once(db, sample_user.id)

    rows = await _rows(db, sample_user.id)
    assert sorted(row.amount_minor for row in rows) == [280000, 304000, 1000000, 1000000]
    assert {row.account_id for row in rows} == {bank.id}
    assert all(row.status == "posted" and row.direction == "expense" for row in rows)
    card = await finance_service.get_account(db, sample_user.id, card.id)
    assert card.is_archived
    await db.refresh(merged)
    assert merged.status == pipeline.AUTO_POSTED
    assert merged.transaction_id in {row.id for row in rows}
    assert await _marker(db, sample_user.id) is not None


async def test_the_repair_is_idempotent(db, sample_user):
    bank = await _bank(db, sample_user.id)
    await _fake_card_state(db, sample_user.id, bank)
    await debit_card_repair.run_once(db, sample_user.id)
    first = [(row.id, row.account_id, row.status) for row in await _rows(db, sample_user.id)]
    await debit_card_repair.run(db, sample_user.id)  # even without the marker
    await debit_card_repair.run_once(db, sample_user.id)
    assert [
        (row.id, row.account_id, row.status) for row in await _rows(db, sample_user.id)
    ] == first


async def test_the_repair_leaves_an_ambiguous_card_alone(db, sample_user):
    bank = await _bank(db, sample_user.id)
    card, _ = await _fake_card_state(db, sample_user.id, bank)
    await _bank(db, sample_user.id, last4="1111")  # now two: resolution would ask

    await debit_card_repair.run_once(db, sample_user.id)

    card = await finance_service.get_account(db, sample_user.id, card.id)
    assert not card.is_archived
    assert {row.account_id for row in await _rows(db, sample_user.id)} == {card.id}


async def test_the_repair_never_touches_an_owner_edited_row_or_a_real_credit_card(db, sample_user):
    bank = await _bank(db, sample_user.id)
    card, _ = await _fake_card_state(db, sample_user.id, bank, edited_first=True)
    await debit_card_repair.run_once(db, sample_user.id)
    edited = next(row for row in await _rows(db, sample_user.id) if row.user_edited)
    assert edited.account_id == card.id  # the owner's row stays where it is
    assert not (await finance_service.get_account(db, sample_user.id, card.id)).is_archived

    await _run(db, sample_user.id, CREDIT_CARD_CHARGE, llm=corpus.RecordedLLM([CREDIT_CARD_CHARGE]))
    real = next(a for a in await _all_accounts(db, sample_user.id) if a.last4 == "1308")
    await debit_card_repair.run(db, sample_user.id)
    assert not (await finance_service.get_account(db, sample_user.id, real.id)).is_archived


async def test_the_repair_posts_a_waiting_cash_withdrawal_as_an_expense(db, sample_user):
    await _bank(db, sample_user.id, last4="0421", institution="ICICI Bank")
    await _run(db, sample_user.id, ICICI_CASH, llm=corpus.RecordedLLM([ICICI_CASH]), own=False)
    (row,) = await _rows(db, sample_user.id)
    # As it waited before the cash rule: typed a transfer, asking its type.
    row.status = "needs_review"
    row.direction = "transfer"
    row.review_question = "₹4,000 — spending or money moved?"
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalar_one()
    candidate.status = pipeline.STAGED
    candidate.review_reasons = ["type_unclear"]
    await db.commit()

    await debit_card_repair.run_once(db, sample_user.id)

    await db.refresh(row)
    assert (row.status, row.direction, row.amount_minor) == ("posted", "expense", 400000)
    assert row.occurred_on == date(2026, 11, 14)
