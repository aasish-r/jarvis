"""Money sent to an account the owner marked ``investment`` is Invested (tracker #3).

The owner's HDFC savings sends money to another HDFC account they use only for
investing ("4522 is an account I send money to for investments. It is not my
account."). Jarvis knew that account as one of theirs (kind ``bank``), so every
payment to it was money Moved between their own accounts. Once the account is
``investment`` kind — a platform, never part of Available — a debit naming it is
an investment out of the bank, booked once, and a credit from it is a redemption.

SYNTHETIC fixtures: the owner profile, digits and references are fakes modelled on
HDFC's own IMPS and RTGS alert wording.
"""

from datetime import datetime

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import own_money
from tests.domains import test_finance_own_money as own
from tests.domains.test_finance_email_pipeline import _rows
from tests.domains.test_finance_own_money_fixes import TO_4522

IMPS_TO_INVESTMENT = own._hdfc(
    "hdfc-imps-to-4522",
    "Account update for your HDFC Bank A/c (IMPS)",
    "Dear Customer, Rs.1,00,000.00 has been debited from your HDFC Bank account XX9556 "
    "on 07-11-26 towards IMPS transfer to A/c x4522. IMPS Ref No. 631100004522.",
    datetime(2026, 11, 7, 9, 30),
    kind="bank_alert",
    transaction_type="transfer",
    amount="Rs.1,00,000.00",
    counterparty="account ending xxxxxxxxxx4522",
    occurred_on="2026-11-07",
    reference_id="631100004522",
    title="IMPS transfer to A/c x4522",
)

# The RTGS alert names the owner as the beneficiary and the account only in the body.
RTGS_TO_INVESTMENT = own._hdfc(
    "hdfc-rtgs-to-4522",
    "Account update for your HDFC Bank A/c (RTGS)",
    "Dear Customer, Rs.2,31,000.00 has been debited from your HDFC Bank account XX9556 "
    "on 19-11-26 towards RTGS to AASISH RAMPALLI, beneficiary account XXXX4522. "
    "UTR HDFCR52026111900001.",
    datetime(2026, 11, 19, 9, 10),
    kind="bank_alert",
    transaction_type="transfer",
    amount="Rs.2,31,000.00",
    counterparty="AASISH RAMPALLI",
    occurred_on="2026-11-19",
    reference_id="HDFCR52026111900001",
    title="RTGS transfer to Aasish Rampalli",
)


@pytest.fixture
async def owner(db, sample_user):
    sample_user.name = own.OWNER
    await db.flush()
    return sample_user


@pytest.fixture(autouse=True)
def _recorded(monkeypatch):
    monkeypatch.setattr(
        own, "EMAILS", (*own.EMAILS, IMPS_TO_INVESTMENT, RTGS_TO_INVESTMENT, TO_4522)
    )


async def _investment_account(db, user_id, *, kind="investment"):
    account = await finance_service.create_account(
        db,
        user_id,
        {"name": "HDFC Bank", "kind": kind, "institution": "HDFC Bank", "last4": "4522"},
    )
    await db.commit()
    return account


async def test_money_sent_to_an_investment_account_is_invested_not_moved(db, owner):
    ids = await own._accounts(db, owner.id)
    investing = await _investment_account(db, owner.id)
    await own._pass(db, owner.id, IMPS_TO_INVESTMENT)

    (row,) = await _rows(db, owner.id)
    assert row.account_id == ids["hdfc"]  # it left the savings account
    assert (row.direction, row.status) == ("investment", "posted")
    assert row.counterparty == "HDFC Bank ••4522"
    assert row.counter_account_id == investing.id  # where it went
    month = await own._month(db, owner.id)
    assert month.invested_minor == 10_000_000
    assert month.moved_minor == 0 and month.spent_minor == 0
    assert [(p.platform, p.amount_minor) for p in month.invested_by_platform] == [
        ("HDFC Bank ••4522", 10_000_000)
    ]


async def test_an_rtgs_to_the_owners_name_into_the_investment_account_is_invested(db, owner):
    await own._accounts(db, owner.id)
    investing = await _investment_account(db, owner.id)
    await own._pass(db, owner.id, RTGS_TO_INVESTMENT)

    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.status) == ("investment", "posted")
    assert row.counter_account_id == investing.id
    month = await own._month(db, owner.id)
    assert month.invested_minor == 23_100_000 and month.moved_minor == 0


async def test_the_same_payment_to_an_own_bank_account_stays_moved(db, owner):
    await own._accounts(db, owner.id)
    savings = await _investment_account(db, owner.id, kind="bank")
    await own._pass(db, owner.id, IMPS_TO_INVESTMENT)

    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.counter_account_id) == ("transfer", savings.id)
    month = await own._month(db, owner.id)
    assert month.moved_minor == 10_000_000 and month.invested_minor == 0


async def test_a_waiting_payment_is_invested_once_its_investment_account_is_added(db, owner):
    ids = await own._accounts(db, owner.id)
    savings = await finance_service.get_account(db, owner.id, ids["hdfc"])
    savings.discovered = True  # the source account still waits for the owner: the row waits too
    await db.commit()
    await own._pass(db, owner.id, TO_4522)
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.status) == ("expense", "needs_review")

    investing = await _investment_account(db, owner.id)
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.counter_account_id) == ("investment", investing.id)

    await finance_service.update_account(db, owner.id, savings, {"name": "HDFC Bank"})
    await db.commit()
    (row,) = await _rows(db, owner.id)
    assert row.status == "posted"
    month = await own._month(db, owner.id)
    assert month.invested_minor == 5_000_000 and month.moved_minor == 0


def test_a_credit_from_an_investment_account_is_a_redemption():
    bank = own._owned_account("bank", "bank", "HDFC Bank", "9556")
    investing = own._owned_account("inv", "investment", "HDFC Bank", "4522")

    def flow(side):
        return own_money.classify(
            side=side,
            account=bank,
            account_kind="bank",
            payees=["account ending XX4522"],
            body="Rs.50,000 credited to your account XX9556 from A/c XX4522",
            owner_name=own.OWNER,
            owned=[bank, investing],
        )

    sent, back = flow("debit"), flow("credit")
    assert (sent.booking_type, sent.counter_account_id) == ("investment", "inv")
    assert (back.booking_type, back.tag, back.counter_account_id) == ("income", "redemption", "inv")
    assert sent.counterparty == back.counterparty == "HDFC Bank investment ••4522"
