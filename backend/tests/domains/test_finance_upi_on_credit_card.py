"""A UPI payment made with a RuPay credit card is on the card, never a bank account (#4).

HDFC lets a RuPay credit card pay over UPI. Its alert arrives with the bank's UPI
subject ("You have done a UPI txn. Check details!") and the model calls it a
``upi_alert``, but the body says the money left the card: "debited from your HDFC
Bank RuPay Credit Card XX1308". Code read the account kind from the model's mail
kind alone (``upi_alert`` → ``bank``), so discovery created a bank account "HDFC
Bank ••1308" beside the real card "HDFC Bank Credit Card ••1308" that the card's own
alerts found; the owner, asked "Is HDFC Bank ••1308 yours?", rightly said yes, and
280 UPI spends sat on a bank account that never had a balance.

The kind now comes from the bank's own words about the owner's instrument. A card
that is only the other leg ("debited from your A/c XX9556 to HDFC Bank Credit Card
XX1308", a bill payment) never turns a bank alert into a card one. All bodies are
SYNTHETIC, modelled on HDFC's alert; digits, VPAs and references are fakes.
"""

from datetime import datetime

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import verify
from app.domains.finance.capture.extraction import EmailExtraction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run

HDFC = "hdfcbank.bank.in"
SENDER = "HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>"
NOW = datetime(2026, 11, 14, 6, 0)


def _email(id, subject, body, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender=SENDER,
        subject=subject,
        dkim=HDFC,
        received=NOW,
        body=body,
        llm=corpus._alert(**{"institution": "HDFC Bank", "occurred_on": "2026-11-14", **llm}),
    )


def _assess(email: corpus.Email) -> verify.Assessment:
    return verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=email.body,
        dkim_domain=email.dkim,
        received_at=email.received,
        subject=email.subject,
    )


def _upi_on_card(n: int, amount: str, *, last4: str | None = "1308") -> corpus.Email:
    return _email(
        f"hdfc-upi-rupay-cc-{n}",
        f"❗  You have done a UPI txn. Check details! ({n})",
        f"Dear Customer, Rs.{amount} has been debited from your HDFC Bank RuPay Credit Card "
        f"XX1308 to VPA metro{n}@ybl HYDERABAD METRO on 14-11-26. Your UPI transaction "
        f"reference number is 63181234000{n}. If you did not authorize this transaction, "
        "please report it by calling on 18002586161 or SMS BLOCK CC 1308 to 7308080808. "
        "Warm Regards, HDFC Bank",
        kind="upi_alert",
        amount=f"Rs.{amount}",
        account_last4=last4,
        counterparty="HYDERABAD METRO",
        merchant="Hyderabad Metro",
        reference_id=f"63181234000{n}",
        confidence=0.6,
    )


UPI_ON_CARD = _upi_on_card(1, "56.00")
UPI_ON_CARD_NO_DIGITS = _upi_on_card(2, "45.00", last4=None)
UPI_REFUND_TO_CARD = _email(
    "hdfc-upi-rupay-cc-refund",
    "❗  You have done a UPI txn. Check details! (refund)",
    "Dear Customer, Rs.120.00 has been credited to your HDFC Bank RuPay Credit Card XX1308 "
    "from VPA shop@ybl CORNER SHOP on 14-11-26. Your UPI transaction reference number is "
    "631812349999.",
    kind="upi_alert",
    direction="credit",
    transaction_type="refund",
    amount="Rs.120.00",
    account_last4="1308",
    counterparty="CORNER SHOP",
)
CARD_CHARGE = _email(
    "hdfc-cc-1308-charge",
    "Rs.612.89 debited via Credit Card **1308",
    "Dear Customer, Rs.612.89 is debited from your HDFC Bank Credit Card ending 1308 towards "
    "BIGBASKET on 14 Nov, 2026 at 10:02:11.",
    kind="card_alert",
    amount="Rs.612.89",
    account_last4="1308",
    merchant="BIGBASKET",
)
BANK_UPI = _email(
    "hdfc-upi-bank",
    "❗  You have done a UPI txn. Check details! (bank)",
    "Dear Customer, Rs.450.00 has been debited from account 9556 to VPA swiggy@icici SWIGGY "
    "on 14-11-26. Your UPI transaction reference number is 631612345678.",
    kind="upi_alert",
    amount="Rs.450.00",
    account_last4="9556",
    counterparty="SWIGGY",
)


def _bill(last4: str) -> corpus.Email:
    return _email(
        f"hdfc-bill-{last4}",
        f"View: Account update for your HDFC Bank A/c ({last4})",
        "Dear Customer, Rs.5,000.00 has been debited from your A/c XX9556 to HDFC Bank Credit "
        "Card XX1308 on 14-11-26.",
        kind="bank_alert",
        amount="Rs.5,000.00",
        account_last4=last4,
        transaction_type="transfer",
        counterparty="HDFC Bank Credit Card",
    )


# --- The kind comes from the bank's words about the owner's instrument ---------------


@pytest.mark.parametrize(
    "email",
    [UPI_ON_CARD, UPI_ON_CARD_NO_DIGITS, UPI_REFUND_TO_CARD],
    ids=lambda email: email.id,
)
def test_a_upi_alert_on_the_owners_credit_card_is_on_the_card(email):
    assessment = _assess(email)
    assert assessment.account_last4 == "1308"
    assert assessment.account_kind == "credit_card"
    assert assessment.account_owned  # "your … Credit Card XX1308", in the bank's words


def test_a_upi_alert_from_a_bank_account_stays_on_the_bank_account():
    assessment = _assess(BANK_UPI)
    assert (assessment.account_last4, assessment.account_kind) == ("9556", "bank")


@pytest.mark.parametrize("last4", ["9556", "1308"])
def test_a_card_that_is_only_the_other_leg_never_makes_a_bank_alert_a_card_one(last4):
    """Paying the card's bill from the bank: the card is where the money went."""
    assessment = _assess(_bill(last4))
    assert assessment.account_kind == "bank"
    if last4 == "1308":
        assert not assessment.account_owned  # the other leg's digits prove nothing


# --- Through capture: one card ••1308, never a bank account beside it ----------------


async def _accounts_1308(db, user_id):
    return [
        (account.kind, account.name, account.discovered)
        for account in await finance_service.list_accounts(db, user_id, include_archived=True)
        if account.last4 == "1308"
    ]


async def test_a_upi_spend_on_a_rupay_card_discovers_the_card(db, sample_user):
    await _run(db, sample_user.id, UPI_ON_CARD, llm=corpus.RecordedLLM([UPI_ON_CARD]), own=False)
    assert await _accounts_1308(db, sample_user.id) == [
        ("credit_card", "HDFC Bank Credit Card", False)
    ]
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "posted" and row.direction == "expense"


@pytest.mark.parametrize("upi_first", [True, False], ids=["upi-first", "card-first"])
async def test_card_alerts_and_upi_alerts_for_one_card_share_one_account(
    db, sample_user, upi_first
):
    """The shapes behind tracker #4: card alerts "debited via Credit Card **1308" and
    UPI alerts on the same RuPay card, in either order."""
    emails = [UPI_ON_CARD, UPI_ON_CARD_NO_DIGITS, CARD_CHARGE]
    if not upi_first:
        emails = [CARD_CHARGE, UPI_ON_CARD, UPI_ON_CARD_NO_DIGITS]
    for email in emails:
        await _run(db, sample_user.id, email, llm=corpus.RecordedLLM(emails), own=False)
    assert await _accounts_1308(db, sample_user.id) == [
        ("credit_card", "HDFC Bank Credit Card", False)
    ]
    (card,) = await finance_service.list_accounts(db, sample_user.id)
    rows = await _rows(db, sample_user.id)
    assert len(rows) == 3
    assert {row.account_id for row in rows} == {card.id}
    assert all(row.status == "posted" for row in rows)


async def test_a_confirmed_card_takes_the_upi_spends_no_question(db, sample_user):
    """The owner already has the card: the UPI spend books on it and asks nothing."""
    await finance_service.create_account(
        db,
        sample_user.id,
        {
            "name": "Tata Neu",
            "kind": "credit_card",
            "institution": "HDFC Bank",
            "last4": "1308",
        },
    )
    await db.commit()
    await _run(db, sample_user.id, UPI_ON_CARD, llm=corpus.RecordedLLM([UPI_ON_CARD]), own=False)
    assert await _accounts_1308(db, sample_user.id) == [("credit_card", "Tata Neu", False)]
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "posted"
    assert row.review_question is None
