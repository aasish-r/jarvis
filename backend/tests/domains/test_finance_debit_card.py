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


# --- Review fixes (#566 T2) ---------------------------------------------------------------

from app.domains.finance.capture import hygiene, own_money  # noqa: E402
from app.domains.finance.models import FinanceAccount  # noqa: E402

# The same 10,000 withdrawal seen by another kind of mail (a different subject and sender
# template) stating a different, differently measured balance: not proof of two payments.
CROSS_TEMPLATE = _email(
    "hdfc-atm-other-template",
    "Alert: cash withdrawn from your HDFC Bank account",
    "Dear Customer, Rs 10000.00 was withdrawn using your HDFC Bank Debit Card ending 2314 at "
    "YELAMANCHILI on 06-03-2026 10:17:09. Available balance Rs 95000.00.",
    amount="Rs 10000.00",
    available_balance="Rs 95000.00",
    occurred_on="2026-03-06",
    occurred_at_text="06-03-2026 10:17:09",
    merchant="YELAMANCHILI",
)


async def _merged_candidates(db):
    return list(
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.status == pipeline.MERGED
                )
            )
        ).scalars()
    )


# 1. The repair re-books what the evidence proves, whoever merged it


async def test_the_repair_rebooks_an_owner_accepted_merge_of_two_same_template_alerts(
    db, sample_user
):
    bank = await _bank(db, sample_user.id)
    _, merged = await _fake_card_state(db, sample_user.id, bank)
    merged.note = "Accepted as the existing expense (strong match)."  # the owner said "same"
    merged.reviewed_at = datetime(2026, 11, 20)
    await db.commit()

    await debit_card_repair.run_once(db, sample_user.id)

    rows = await _rows(db, sample_user.id)
    assert sorted(row.amount_minor for row in rows) == [280000, 304000, 1000000, 1000000]
    await db.refresh(merged)
    assert merged.status == pipeline.AUTO_POSTED


async def test_the_repair_leaves_a_cross_template_merge_alone(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, CROSS_TEMPLATE]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    assert len(await _rows(db, sample_user.id)) == 1  # today's matching still merges them
    assert len(await _merged_candidates(db)) == 1

    await debit_card_repair.run(db, sample_user.id)

    assert len(await _rows(db, sample_user.id)) == 1
    assert len(await _merged_candidates(db)) == 1


async def test_the_repair_leaves_the_same_alert_stored_twice_alone(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_A_REPEAT]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    await debit_card_repair.run(db, sample_user.id)
    assert len(await _rows(db, sample_user.id)) == 1
    assert len(await _merged_candidates(db)) == 1


async def test_the_repair_only_rebooks_on_a_bank_account(db, sample_user):
    bank = await _bank(db, sample_user.id)
    _, merged = await _fake_card_state(db, sample_user.id, bank)
    # The candidate's account is a credit card now (and stays one): never re-booked.
    real = await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Card", "kind": "credit_card", "institution": "HDFC Bank", "last4": "1308"},
    )
    merged.account_id = real.id
    await db.commit()
    rebooked, failed = await debit_card_repair._fix_lost_withdrawals(db, sample_user.id)
    assert (rebooked, failed) == (0, 0)


# 2. Every strong-match lookup applies the rule; 3. only the same template splits


async def test_the_second_march_withdrawal_accepted_after_another_question_stays_its_own_row(
    db, sample_user
):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_B]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    first, second = await _rows(db, sample_user.id)
    # B waited on another question; the owner now accepts it.
    second.status = "needs_review"
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == second.id
            )
        )
    ).scalar_one()
    candidate.status = pipeline.STAGED
    candidate.review_reasons = ["type_unclear"]
    await db.commit()

    await pipeline.accept_candidate(db, sample_user.id, candidate.id)

    rows = await _rows(db, sample_user.id)
    assert [(row.amount_minor, row.status) for row in rows] == [(1000000, "posted")] * 2
    await db.refresh(candidate)
    assert candidate.status == pipeline.CHOSEN and candidate.transaction_id == second.id


async def test_a_same_payment_answer_on_a_pair_the_evidence_proves_separate_books_its_own_row(
    db, sample_user
):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_B]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    _, second = await _rows(db, sample_user.id)
    second.status = "needs_review"
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == second.id
            )
        )
    ).scalar_one()
    candidate.status = pipeline.STAGED
    candidate.review_reasons = ["possible_duplicate"]
    await db.commit()

    await finance_service.update_transaction(
        db, sample_user.id, second, {"duplicate_answer": "same"}
    )

    rows = await _rows(db, sample_user.id)
    assert [(row.amount_minor, row.status) for row in rows] == [(1000000, "posted")] * 2


async def test_two_templates_with_different_balances_still_merge(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, CROSS_TEMPLATE]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    assert len(await _rows(db, sample_user.id)) == 1


# 4. Debit-card detection reads only the transaction sentence

CREDIT_WITH_DEBIT_FOOTER = (
    "Dear Customer, Rs.612.89 is debited from your HDFC Bank Credit Card ending 1308 towards "
    "BIGBASKET on 14 Nov, 2026. Not you? Block your debit card 5678 or call 1800."
)
DEBIT_WITH_CREDIT_FOOTER = (
    "Dear Customer, Rs.3040.00 is debited from your HDFC Bank Debit Card ending 2314 at RRR "
    "LIQUOR MART on 31 Oct, 2026. Apply for the HDFC Bank credit card today and earn rewards."
)


def test_a_credit_card_alert_with_a_block_debit_card_footer_stays_a_credit_card():
    assert verify.debit_card_last4(CREDIT_WITH_DEBIT_FOOTER) is None
    email = _email(
        "credit-footer",
        "Rs.612.89 debited via Credit Card **1308",
        CREDIT_WITH_DEBIT_FOOTER,
        account_last4="1308",
        amount="Rs.612.89",
        merchant="BIGBASKET",
    )
    assert _assess(email).account_kind == "credit_card"


def test_a_debit_card_mail_with_a_credit_card_promo_footer_is_still_a_debit_card():
    assert verify.debit_card_last4(DEBIT_WITH_CREDIT_FOOTER) == "2314"


@pytest.mark.parametrize(
    "body",
    [
        "Rs.50.00 is debited from your account. Block your debit card 5678 if not you.",
        "Rs.50.00 is debited via Debit Card 1234 5678 at SHOP.",
    ],
)
def test_a_bare_or_footer_debit_card_number_decides_nothing(body):
    assert verify.debit_card_last4(body) is None


# 5. Cash wording only where it describes this transaction


def _flow(body, payee, *, account, owned, amount_minor=1200000, side="debit"):
    return own_money.classify(
        side=side,
        account=account,
        account_kind=account.kind,
        payees=[payee],
        body=body,
        owner_name=None,
        owned=owned,
        amount_minor=amount_minor,
    )


def _acct(id, kind, last4, institution):
    return FinanceAccount(id=id, kind=kind, last4=last4, institution=institution, name=institution)


def test_a_loan_emi_whose_footer_mentions_a_cash_withdrawal_limit_stays_a_loan_payment():
    bank = _acct("b", "bank", "9556", "HDFC Bank")
    loan = _acct("l", "loan", "7788", "Bajaj Finance")
    flow = _flow(
        "Rs 12,000.00 has been debited from your account towards loan 7788 EMI. Your daily "
        "cash withdrawal limit is Rs 50,000.00. Visit hdfcbank.com.",
        "BAJAJ FINANCE",
        account=bank,
        owned=[bank, loan],
    )
    assert flow is not None and flow.rule == "loan_payment"


def test_a_cash_deposit_is_never_an_expense():
    bank = _acct("b", "bank", "9556", "HDFC Bank")
    flow = _flow(
        "Rs 5,000.00 cash deposit credited to your account by CASH DEPOSIT at ATM.",
        "CASH DEPOSIT",
        account=bank,
        owned=[bank],
        side="credit",
    )
    assert flow is None or flow.booking_type != "expense"
    assert not hygiene.says_cash_withdrawal("CASH DEPOSIT", body="cash deposit at ATM, Rs 5000")


def test_cash_wording_in_a_footer_never_counts():
    assert not hygiene.says_cash_withdrawal(
        None, body="Rs 99 debited at SHOP. Your daily cash withdrawal limit is Rs 50000."
    )
    assert hygiene.says_cash_withdrawal("NFS*CASH WDL*43")
    assert hygiene.says_cash_withdrawal(None, body="Rs 99 debited for ATM withdrawal at X.")


# 6. A posted cash row's candidate leaves STAGED, 7. the marker, 8. balances


async def _waiting_cash(db, user_id):
    await _bank(db, user_id, last4="0421", institution="ICICI Bank")
    await _run(db, user_id, ICICI_CASH, llm=corpus.RecordedLLM([ICICI_CASH]), own=False)
    (row,) = await _rows(db, user_id)
    row.status = "needs_review"
    row.direction = "transfer"
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalar_one()
    candidate.status = pipeline.STAGED
    candidate.review_reasons = ["type_unclear"]
    await db.commit()
    return row, candidate


async def test_a_posted_cash_rows_candidate_is_no_longer_staged(db, sample_user):
    row, candidate = await _waiting_cash(db, sample_user.id)
    await debit_card_repair.run_once(db, sample_user.id)
    await db.refresh(candidate)
    assert candidate.status == pipeline.AUTO_POSTED
    assert candidate.transaction_id == row.id


async def test_the_marker_waits_while_a_card_cannot_be_moved_and_stops_after_the_cap(
    db, sample_user
):
    bank = await _bank(db, sample_user.id)
    await _fake_card_state(db, sample_user.id, bank)
    await _bank(db, sample_user.id, last4="1111")  # ambiguous: the card is left alone

    await debit_card_repair.run_once(db, sample_user.id)
    marker = await _marker(db, sample_user.id)
    assert marker.watermark != debit_card_repair.VERSION  # not done: runs again

    for _ in range(debit_card_repair.MAX_RUNS):
        await debit_card_repair.run_once(db, sample_user.id)
    marker = await _marker(db, sample_user.id)
    assert marker.watermark == debit_card_repair.VERSION  # gave up, logged
    assert marker.last_error


async def test_the_marker_is_set_when_nothing_is_left_to_do(db, sample_user):
    bank = await _bank(db, sample_user.id)
    await _fake_card_state(db, sample_user.id, bank)
    await debit_card_repair.run_once(db, sample_user.id)
    marker = await _marker(db, sample_user.id)
    assert marker.watermark == debit_card_repair.VERSION and marker.last_error is None


async def test_the_repair_moves_no_balance(db, sample_user):
    bank = await _bank(db, sample_user.id)
    bank.balance_minor = 5_000_000
    card, _ = await _fake_card_state(db, sample_user.id, bank)
    card.balance_minor = 123_400
    await db.commit()

    await debit_card_repair.run_once(db, sample_user.id)

    accounts = {a.id: a for a in await _all_accounts(db, sample_user.id)}
    assert accounts[bank.id].balance_minor == 5_000_000  # HDFC's own notices set it
    assert accounts[card.id].balance_minor == 123_400  # the fake card's figure is untouched


# --- Second review round (T3) ---------------------------------------------------------

ACCOUNT_VIA_CARD = (
    "Rs.500.00 debited from your account via your Debit Card XX2314 at AMAZON on 06-03-2026."
)


async def test_a_debit_cards_digits_are_never_taken_as_an_accounts_last4(db, sample_user):
    email = _email(
        "via-card", "Rs.500 debited", ACCOUNT_VIA_CARD, account_last4=None, amount="Rs.500.00"
    )
    assessment = _assess(email)
    assert assessment.account_kind == "bank"
    assert assessment.account_last4 is None
    await _bank(db, sample_user.id)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    accounts = await _all_accounts(db, sample_user.id)
    assert not any(a.last4 == "2314" for a in accounts)


NO_DOT_BODY = (
    "Dear Card Holder, Rs 2800.00 spent using your HDFC Bank Debit Card No. XX2314 for ATM "
    "withdrawal on 02-01-2026."
)


def test_no_dot_does_not_split_the_card_number_off():
    assert "XX2314" in hygiene.transaction_text(NO_DOT_BODY)
    assert verify.debit_card_last4(NO_DOT_BODY) == "2314"
    assert verify.debit_card_last4("Rs. 500 debited using HDFC Bank Debit Card XX2314.") == "2314"


SMS_BODY = (
    "Rs 500 spent on HDFC Debit Card XX2314 at AMAZON on 06-03 Avl Bal Rs 1000 Not you? "
    "Call 18002586161"
)
SMS_CASH = (
    "Rs 500 ATM withdrawal on HDFC Debit Card XX2314 on 06-03 Avl Bal Rs 1000 Not you? Call 1800"
)


def test_a_footer_word_cuts_the_footer_not_the_transaction_sentence():
    assert verify.debit_card_last4(SMS_BODY) == "2314"
    assert "Call" not in hygiene.transaction_text(SMS_BODY)
    assert hygiene.says_cash_withdrawal(None, body=SMS_CASH)
    assert verify.debit_card_last4(SMS_CASH) == "2314"


@pytest.mark.parametrize(
    "text",
    ["Rs 100 withdrawn at ATM", "Rs 100 withdrawn from ATM", "Rs 100 cash withdrawn near you"],
)
def test_withdrawn_at_atm_and_cash_withdrawn_are_cash(text):
    assert hygiene.says_cash_withdrawal(text)


def test_a_debit_card_payment_is_still_a_debit_card():
    body = "Debit Card payment of Rs 500 made at AMAZON using Debit Card XX2314."
    assert verify.debit_card_last4(body) == "2314"
    assert verify.debit_card_last4("Paid Rs 500 on your Credit Card for Debit Card XX2314") is None


async def test_same_one_on_proven_separate_pair_keeps_the_row_on_its_next_question(db, sample_user):
    await _bank(db, sample_user.id)
    emails = [ATM_A, ATM_B]
    await _run(db, sample_user.id, *emails, llm=corpus.RecordedLLM(emails), own=False)
    _, second = await _rows(db, sample_user.id)
    second.status = "needs_review"
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == second.id
            )
        )
    ).scalar_one()
    candidate.status = pipeline.STAGED
    candidate.review_reasons = ["possible_duplicate", "type_unclear"]
    second.review_question = "Is this a repeat of the earlier withdrawal?"
    await db.commit()

    await finance_service.update_transaction(
        db, sample_user.id, second, {"duplicate_answer": "same"}
    )

    await db.refresh(second)
    await db.refresh(candidate)
    assert second.status == "needs_review" and second.deleted_at is None
    assert candidate.status == pipeline.STAGED
    assert candidate.review_reasons == ["type_unclear"]
    type_question, _ = pipeline.review_prompt(
        "type_unclear",
        amount_minor=second.amount_minor,
        payee=second.merchant or second.counterparty,
        direction=second.direction,
        day=second.occurred_on,
    )
    assert second.review_question == type_question  # no longer the repeat question


async def test_the_repair_leaves_an_owner_edited_row_and_its_candidate_on_the_card(db, sample_user):
    bank = await _bank(db, sample_user.id)
    card, _ = await _fake_card_state(db, sample_user.id, bank, edited_first=True)

    await debit_card_repair.run_once(db, sample_user.id)

    rows = await _rows(db, sample_user.id)
    edited = next(row for row in rows if row.user_edited)
    others = [row for row in rows if not row.user_edited]
    assert edited.account_id == card.id and all(row.account_id == bank.id for row in others)
    on_card = (
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.account_id == card.id)
            )
        )
        .scalars()
        .all()
    )
    assert {c.transaction_id for c in on_card} == {edited.id}  # the candidate stays with its row
    assert not (await finance_service.get_account(db, sample_user.id, card.id)).is_archived
    marker = await _marker(db, sample_user.id)
    assert marker.watermark != debit_card_repair.VERSION  # not done: retried, then capped


BANK_ACCOUNT_ALERT = _email(
    "hdfc-acct-debit-nb",
    "Rs.5000.00 debited from A/c XX9556",
    "Dear Customer, Rs.5000.00 is debited from your HDFC Bank A/c XX9556 at KUKATPALLY ATM on "
    "07-03-2026 09:00:00.",
    kind="bank_alert",
    account_last4="9556",
    amount="Rs.5000.00",
    occurred_on="2026-03-07",
    merchant="KUKATPALLY",
)


async def test_the_repair_merges_a_moved_row_into_the_banks_own_alert_of_the_same_withdrawal(
    db, sample_user
):
    bank = await _bank(db, sample_user.id)
    await _run(
        db,
        sample_user.id,
        ATM_NO_BALANCE_A,
        llm=corpus.RecordedLLM([ATM_NO_BALANCE_A]),
        own=False,
    )
    card = await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "HDFC Bank Credit Card", "kind": "credit_card", "institution": "HDFC Bank",
         "last4": "2314"},
    )  # fmt: skip
    (r1,) = await _rows(db, sample_user.id)
    r1.account_id = card.id
    for each in (await db.execute(select(FinanceCaptureCandidate))).scalars():
        each.account_id = card.id
    await db.commit()
    await _run(
        db,
        sample_user.id,
        BANK_ACCOUNT_ALERT,
        llm=corpus.RecordedLLM([BANK_ACCOUNT_ALERT]),
        own=False,
    )
    assert len(await _rows(db, sample_user.id)) == 2  # the same withdrawal, twice

    await debit_card_repair.run_once(db, sample_user.id)

    rows = await _rows(db, sample_user.id)
    assert [(row.amount_minor, row.account_id) for row in rows] == [(500000, bank.id)]
    await db.refresh(r1)
    assert r1.deleted_at is not None
    merged = (
        await db.execute(
            select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.status == pipeline.MERGED)
        )
    ).scalar_one()
    assert merged.transaction_id == rows[0].id


def test_an_unknown_watermark_counts_as_no_runs():
    assert debit_card_repair._runs_in("garbage") == 0
    assert debit_card_repair._runs_in("debit-card-repair-v1:x") == 0
    assert debit_card_repair._runs_in("other:3") == 0
    assert debit_card_repair._runs_in(f"{debit_card_repair.VERSION}:3") == 3
    assert debit_card_repair._runs_in(None) == 0


async def test_run_once_survives_an_unknown_watermark(db, sample_user):
    bank = await _bank(db, sample_user.id)
    await _fake_card_state(db, sample_user.id, bank)
    db.add(
        FinanceImportCursor(
            user_id=sample_user.id, source=debit_card_repair.SOURCE, watermark="mystery"
        )
    )
    await db.commit()
    await debit_card_repair.run_once(db, sample_user.id)
    marker = await _marker(db, sample_user.id)
    assert marker.watermark == debit_card_repair.VERSION


async def test_a_failed_booking_keeps_the_records_earlier_reading(db, sample_user, monkeypatch):
    from app.domains.finance.capture import processor
    from tests.domains.test_finance_email_pipeline import _record, _store

    await _bank(db, sample_user.id)
    await _store(db, sample_user.id, ATM_A)
    record = await _record(db, sample_user.id, ATM_A.id)
    before = record.extraction_encrypted
    context = await processor.owner_context(db, sample_user.id)

    async def boom(*args, **kwargs):
        raise RuntimeError("booking failed")

    monkeypatch.setattr(processor, "_book", boom)
    with pytest.raises(RuntimeError):
        await processor.apply_extraction(
            db,
            sample_user.id,
            record,
            ATM_A.body,
            EmailExtraction.model_validate(ATM_A.llm),
            model="m",
            context=context,
        )
    assert record.extraction_encrypted == before


# #566 T4 -------------------------------------------------------------------------

LIMIT_BODY = (
    "Rs.500.00 debited via your Debit Card XX2314 at SWIGGY on 14-11-26; daily limit Rs 50,000"
)


def test_a_limit_phrase_inside_the_transaction_sentence_keeps_the_debit_card():
    assert "XX2314" in hygiene.transaction_text(LIMIT_BODY)
    assert verify.debit_card_last4(LIMIT_BODY) == "2314"
    assessment = _assess(_email("limit-1", "Debit card alert", LIMIT_BODY, amount="Rs.500.00"))
    assert assessment.account_kind == "bank"
    assert assessment.account_kind != "credit_card"


def test_a_limit_sentence_alone_is_still_a_footer():
    body = "Your daily cash withdrawal limit is Rs 50,000."
    assert hygiene.transaction_text(body) == ""
    assert not hygiene.says_cash_withdrawal(None, body=body)


def test_at_atm_alone_is_cash_in_a_debit_sentence():
    body = "Rs.2000 debited via Debit Card XX2314 at ATM on 14-11-26."
    assert hygiene.says_cash_withdrawal(None, body=body)
    footer = (
        "Rs.500 debited via Debit Card XX2314 at SWIGGY. Daily cash withdrawal limit Rs 50,000."
    )
    assert not hygiene.says_cash_withdrawal(None, body=footer)
    deposit = "Rs.2000 deposited via Cash Deposit Machine at ATM on 14-11-26."
    assert not hygiene.says_cash_withdrawal(None, body=deposit)


async def test_a_rebooked_row_keeps_the_originals_open_type_question(db, sample_user):
    bank = await _bank(db, sample_user.id)
    _, merged = await _fake_card_state(db, sample_user.id, bank)
    kept = await finance_service.get_transaction(db, sample_user.id, merged.transaction_id)
    original = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == kept.id,
                FinanceCaptureCandidate.status != pipeline.MERGED,
            )
        )
    ).scalar_one()
    original.status = pipeline.STAGED
    original.review_reasons = ["type_unclear"]
    kept.status = "needs_review"
    await db.commit()

    await debit_card_repair._fix_fake_cards(db, sample_user.id)
    # The re-book step alone: the cash pass after it posts a cash row that waits only on
    # its type (a separate rule).
    assert await debit_card_repair._fix_lost_withdrawals(db, sample_user.id) == (1, 0)

    await db.refresh(merged)
    assert merged.status == pipeline.STAGED
    assert merged.review_reasons == ["type_unclear"]
    row = await finance_service.get_transaction(db, sample_user.id, merged.transaction_id)
    assert row.id != kept.id and row.status == "needs_review" and row.review_question


async def test_a_failing_statement_handler_keeps_the_records_earlier_reading(
    db, sample_user, monkeypatch
):
    from app.domains.finance.capture import processor
    from tests.domains.test_finance_email_pipeline import _record, _store

    await _bank(db, sample_user.id)
    await _store(db, sample_user.id, ATM_A)
    record = await _record(db, sample_user.id, ATM_A.id)
    before = record.extraction_encrypted
    context = await processor.owner_context(db, sample_user.id)

    async def boom(*args, **kwargs):
        raise RuntimeError("statement failed")

    monkeypatch.setattr(processor, "handle_statement", boom)
    extraction = EmailExtraction.model_validate({**ATM_A.llm, "kind": "statement"})
    with pytest.raises(RuntimeError):
        await processor.apply_extraction(
            db, sample_user.id, record, ATM_A.body, extraction, model="m", context=context
        )
    assert record.extraction_encrypted == before
