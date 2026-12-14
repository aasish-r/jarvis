"""A debit card alert is on the bank account; alerts that state different times are two.

Production (HDFC): "Thank you for using your HDFC Bank Debit Card ending 2314 for ATM
withdrawal …" arrived as a ``card_alert``, and code took every card alert to be on a
credit card, so capture discovered "HDFC Bank Credit Card ••2314" and booked the
owner's ATM withdrawals and debit-card spends on it. A debit card is a way into a
bank account: the alert is on the owner's one bank account at that bank, and the
card's digits never name it.

The same card showed a second defect: two ₹10,000 ATM withdrawals at 10:17:09 and
10:18:17 the same day merged as one ("same account, amount, day and merchant").
Alerts that each state a different time of day are two payments.

Bodies are SYNTHETIC copies of HDFC's wording; digits and places are fakes.
"""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import requeue, verify
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import FinanceCaptureCandidate
from app.domains.finance.models import FinanceAccount
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run

HDFC = "hdfcbank.bank.in"
SENDER = "HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>"


def _email(id, subject, body, received, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender=SENDER,
        subject=subject,
        dkim=HDFC,
        received=received,
        body=body,
        llm=corpus._alert(**{"kind": "card_alert", "institution": "HDFC Bank", **llm}),
    )


def _atm(n: int, at: str, balance: str) -> corpus.Email:
    return _email(
        f"hdfc-dc-atm-{n}",
        f"View: Account update for your HDFC Bank A/c ({n})",
        "Dear Card Holder, Thank you for using your HDFC Bank Debit Card ending 2314 for ATM "
        f"withdrawal for Rs 10000.00 in VISAKHAPATNAM at YELAMANCHILI on 06-03-2026 {at}. "
        f"After the above transaction, the total available balance on your card is Rs {balance}. "
        "Not you? Please sms BLOCK DEBIT CARD 2314 to 7308080808 to block the card immediately.",
        datetime(2026, 3, 6, 4, 47 + n),
        amount="Rs 10000.00",
        account_last4="2314",
        merchant="YELAMANCHILI",
        place="Visakhapatnam",
        occurred_on="2026-03-06",
        occurred_at_text=f"06-03-2026 {at}",
        title="ATM withdrawal",
    )


ATM_1 = _atm(1, "10:17:09", "110819.76")
ATM_2 = _atm(2, "10:18:17", "100819.76")
ATM_1_AGAIN = corpus.Email(**{**ATM_1.__dict__, "id": "hdfc-dc-atm-1-again"})
PURCHASE = _email(
    "hdfc-dc-purchase",
    "Rs.3040.00 debited via Debit Card **2314",
    "Dear Customer, Greetings from HDFC Bank! Rs.3040.00 is debited from your HDFC Bank Debit "
    "Card ending 2314 at RRR LIQUOR MART on 31 Oct, 2026 at 15:55:18. If you did not authorize "
    'this transaction, SMS "BLOCK DEBIT CARD 2314" to 7308080808.',
    datetime(2026, 10, 31, 10, 25),
    amount="Rs.3040.00",
    account_last4="2314",
    merchant="RRR LIQUOR MART",
    occurred_on="2026-10-31",
    occurred_at_text="31 Oct, 2026 at 15:55:18",
)
CREDIT_CARD_CHARGE = corpus.HDFC_CARD_FUEL


def _assess(email: corpus.Email) -> verify.Assessment:
    return verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=email.body,
        dkim_domain=email.dkim,
        received_at=email.received,
        subject=email.subject,
    )


async def _own(db, user_id, *accounts):
    for last4, kind in accounts:
        await finance_service.create_account(
            db,
            user_id,
            {
                "name": "HDFC Bank" if kind == "bank" else "HDFC Bank Credit Card",
                "kind": kind,
                "institution": "HDFC Bank",
                "last4": last4,
            },
        )
    await db.commit()


async def _accounts(db, user_id):
    return {
        (account.kind, account.last4, account.is_archived)
        for account in await finance_service.list_accounts(db, user_id, include_archived=True)
    }


async def _capture(db, user_id, *emails):
    for email in emails:
        await _run(db, user_id, email, llm=corpus.RecordedLLM(list(emails)), own=False)


# --- Verification: the kind and digits come from the bank's words -----------------


@pytest.mark.parametrize("email", [ATM_1, PURCHASE], ids=lambda email: email.id)
def test_a_debit_card_alert_is_on_a_bank_account_never_the_cards_digits(email):
    assessment = _assess(email)
    assert assessment.account_kind == "bank"
    assert assessment.account_last4 is None  # 2314 is the card, not the account
    assert assessment.sender_account_ok  # the sender's one bank account may be it


def test_a_credit_card_alert_stays_on_the_card():
    assessment = _assess(CREDIT_CARD_CHARGE)
    assert (assessment.account_kind, assessment.account_last4) == ("credit_card", "2210")


def test_a_body_naming_a_credit_card_is_never_read_as_a_debit_card():
    body = (
        "Thank you for using your HDFC Bank Credit Card ending 2210 for Rs 500.00 at SHOP on "
        "12-11-2026. Your debit card is not affected."
    )
    assert not verify.on_debit_card(body)


@pytest.mark.parametrize(
    ("text", "body", "expected"),
    [
        ("06-03-2026 10:17:09", "on 06-03-2026 10:17:09.", "10:17:09"),
        ("06-03-2026 10:17", "on 06-03-2026 10:17:09.", "10:17:09"),  # the body's precision
        ("31 Oct at 3:55 PM", "on 31 Oct at 3:55 PM.", "15:55"),
        ("06-03-2026 10:17:09", "on 06-03-2026.", None),  # a time the body never says
        (None, "at 10:17:09", None),
    ],
)
def test_the_stated_time_is_only_one_the_body_says(text, body, expected):
    assert verify.stated_time(text, body) == expected


@pytest.mark.parametrize(
    ("left", "right", "same"),
    [
        ("10:17:09", "10:18:17", False),
        ("10:17:09", "10:17:09", True),
        ("10:17", "10:17:09", True),
        ("10:17:09", "10:17:50", False),
        (None, "10:17:09", True),
    ],
)
def test_two_stated_times_are_one_moment_only_when_nothing_tells_them_apart(left, right, same):
    assert verify.same_moment(left, right) is same


# --- Capture: debit card spends land on the bank account --------------------------


async def test_debit_card_alerts_book_on_the_owners_one_bank_account(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"), ("9649", "credit_card"))
    await _capture(db, user_id, PURCHASE, ATM_1)
    (bank,) = [a for a in await finance_service.list_accounts(db, user_id) if a.kind == "bank"]
    rows = await _rows(db, user_id)
    assert len(rows) == 2
    assert {row.account_id for row in rows} == {bank.id}
    assert all(row.status == "posted" for row in rows)
    # No account was discovered for the card's digits, and no balance was taken
    # ("available balance on your card" names no account).
    assert await _accounts(db, user_id) == {("bank", "9556", False), ("credit_card", "9649", False)}
    assert bank.balance_minor in (None, 0)


async def test_with_two_bank_accounts_at_the_bank_it_asks_which(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"), ("1111", "bank"))
    await _capture(db, user_id, PURCHASE)
    (row,) = await _rows(db, user_id)
    assert row.account_id is None and row.status == "needs_review"
    assert await _accounts(db, user_id) == {("bank", "9556", False), ("bank", "1111", False)}


# --- Capture: two withdrawals a minute apart are two rows --------------------------


async def test_two_withdrawals_that_state_different_times_are_two_rows(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"))
    await _capture(db, user_id, ATM_1, ATM_2)
    rows = await _rows(db, user_id)
    assert len(rows) == 2
    assert all(row.status == "posted" for row in rows)


async def test_the_same_alert_twice_still_merges(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"))
    await _capture(db, user_id, ATM_1, ATM_1_AGAIN)
    (row,) = await _rows(db, user_id)
    statuses = sorted(
        c.status
        for c in (
            await db.execute(
                select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
            )
        ).scalars()
    )
    assert statuses == ["auto_posted", "merged"]


# --- requeue-v7: the production rows are repaired -----------------------------------


async def _candidates(db, user_id):
    result = await db.execute(
        select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
    )
    return list(result.scalars())


async def test_rows_on_a_debit_card_booked_as_a_credit_card_move_to_the_bank(db, sample_user):
    """The production state: "HDFC Bank Credit Card ••2314" holding debit-card rows."""
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"))
    await _capture(db, user_id, PURCHASE, ATM_1)
    (bank,) = await finance_service.list_accounts(db, user_id)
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
    for row in await _rows(db, user_id):
        row.account_id = card.id
    for candidate in await _candidates(db, user_id):
        candidate.account_id, candidate.account_last4 = card.id, "2314"
    await db.commit()

    assert await requeue.move_debit_card_rows(db, user_id) == 1
    await db.commit()
    assert {row.account_id for row in await _rows(db, user_id)} == {bank.id}
    assert {(c.account_id, c.account_last4) for c in await _candidates(db, user_id)} == {
        (bank.id, "9556")
    }
    archived = await db.get(FinanceAccount, card.id)
    assert archived.is_archived and archived.archived_at is not None
    assert await requeue.move_debit_card_rows(db, user_id) == 0  # once


async def test_a_card_the_owner_used_elsewhere_is_left_alone(db, sample_user):
    """A bill on the card, or a real credit-card alert on it: not a debit card."""
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"), ("2210", "credit_card"))
    await _capture(db, user_id, CREDIT_CARD_CHARGE)
    assert await requeue.move_debit_card_rows(db, user_id) == 0
    assert ("credit_card", "2210", False) in await _accounts(db, user_id)


async def test_a_withdrawal_merged_into_another_minute_books_on_its_own(db, sample_user):
    """The production state: the 10:17 withdrawal merged into the 10:18 one, before
    candidates kept their stated time."""
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"))
    await _capture(db, user_id, ATM_2)
    for candidate in await _candidates(db, user_id):
        candidate.stated_time = None  # booked before the column existed
    await db.commit()
    await _capture(db, user_id, ATM_1)
    assert len(await _rows(db, user_id)) == 1
    assert sorted(c.status for c in await _candidates(db, user_id)) == ["auto_posted", "merged"]

    assert await requeue.split_told_apart(db, user_id) == 1
    await db.commit()
    rows = await _rows(db, user_id)
    assert len(rows) == 2 and all(row.status == "posted" for row in rows)
    assert sorted(c.status for c in await _candidates(db, user_id)) == [
        "auto_posted",
        "auto_posted",
    ]
    assert await requeue.split_told_apart(db, user_id) == 0  # once


async def test_a_repeat_alert_that_states_the_same_time_stays_merged(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, ("9556", "bank"))
    await _capture(db, user_id, ATM_1, ATM_1_AGAIN)
    assert await requeue.split_told_apart(db, user_id) == 0
    assert len(await _rows(db, user_id)) == 1
