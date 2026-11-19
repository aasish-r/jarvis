"""Own-money fixes from the prod review-queue audit: card purchases, the owner's own
name, accounts that appear after their transfers, and a repeated card-bill question.

SYNTHETIC: the owner is "Ravi" (a made-up one-word profile name), payees are fakes.
"""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.domains.finance import probably_spending
from app.domains.finance import service as finance_service
from app.domains.finance.capture import hygiene, own_money, pipeline, requeue
from app.domains.finance.capture.models import FinanceCaptureCandidate
from tests.domains import test_finance_money_hygiene as hyg
from tests.domains import test_finance_own_money as own
from tests.domains.test_finance_email_pipeline import _rows


@pytest.fixture
async def ravi(db, sample_user):
    sample_user.name = "Ravi"
    sample_user.email = "ravi.tejaswi@example.com"
    await db.flush()
    return sample_user


# --- Fix 1: a card purchase is spending, a card bill is money moved ---------------


def test_the_credit_card_tag_alone_is_not_own_money():
    assert not hygiene.has_own_money_tag(["food-delivery", "swiggy", "credit-card"])
    assert hygiene.has_own_money_tag(["loan"]) and hygiene.has_own_money_tag(["transfer"])


def _qualifies(**kw):
    base = {
        "direction": "expense",
        "reasons": ["new_account"],
        "counterparty": None,
        "merchant": "Swiggy",
        "title": "Swiggy",
        "tags": ["food-delivery", "credit-card"],
    }
    base.update(kw)
    return probably_spending.qualifies(**base)


def test_a_tagged_card_purchase_counts_as_probably_spending_but_a_card_bill_does_not():
    assert _qualifies()
    assert not _qualifies(merchant="CRED Club", counterparty="CRED Club", tags=["credit-card"])
    assert not _qualifies(merchant="ICICI BANK CREDIT CARD", tags=["credit-card"])


async def test_a_posted_card_purchase_is_not_re_asked_but_a_card_bill_is(db, ravi, monkeypatch):
    await own._accounts(db, ravi.id)
    swiggy = hyg._upi(
        "hdfc-upi-swig-000001",
        "SWIGGY",
        8568,
        datetime(2026, 11, 5, 5, 0),
        tags=["food-delivery", "swiggy", "credit-card"],
    )
    bill = hyg._upi(
        "hdfc-upi-bill-000002",
        "ICICI BANK CREDIT CARD XXXXXXXXXXXX8003",
        12_000,
        datetime(2026, 11, 6, 5, 0),
        tags=["credit-card"],
    )
    await hyg._before_hygiene(db, ravi.id, swiggy, bill, monkeypatch=monkeypatch)
    assert await own_money.raise_hygiene_questions(db, ravi.id) == 1
    rows = await hyg._by_ref(db, ravi.id)
    assert rows[swiggy.id].status == "posted"
    assert rows[bill.id].status == "needs_review"


async def test_requeue_posts_a_card_tagged_purchase_but_a_loan_keeps_asking(db, ravi, monkeypatch):
    await own._accounts(db, ravi.id)
    loan = hyg._upi(
        "hdfc-upi-emi-000007",
        "BAJAJ FINANCE",
        30_000,
        datetime(2026, 11, 5, 5, 0),
        tags=["upi", "loan"],
    )
    swiggy = hyg._upi(
        "hdfc-upi-swig-000008",
        "SWIGGY",
        856,
        datetime(2026, 11, 5, 6, 0),
        tags=["food-delivery", "credit-card"],
    )
    await hyg._before_hygiene(db, ravi.id, loan, swiggy, monkeypatch=monkeypatch)
    # Both were asked "spending or money moved?" before the card-tag fix.
    for row in (await hyg._by_ref(db, ravi.id)).values():
        await finance_service.update_transaction(
            db,
            ravi.id,
            row,
            {"status": "needs_review", "review_question": "Spending or money moved?"},
            owner_edit=False,
        )
        candidate = await finance_service._staged_candidate_of(db, ravi.id, row.id)
        candidate.review_reasons = ["type_unclear"]
    await db.commit()

    await requeue.requeue_v2(db, ravi.id)
    await db.commit()
    rows = await hyg._by_ref(db, ravi.id)
    assert rows[swiggy.id].status == "posted" and rows[swiggy.id].direction == "expense"
    assert rows[loan.id].status == "needs_review"


# --- Fix 2: the owner's own name ------------------------------------------------


def test_a_one_word_owner_needs_corroboration_for_a_surname():
    match = own_money.is_own_name
    assert not match("RAVI TEJASWI", "Ravi")  # nothing says the surname is theirs
    for payee in (
        "RAVI TEJASWI",
        "TEJASWI RAVI",
        "TEJASWIRAVI",
        "RAVITEJASWI",
        "neokred.3809-1234@equitas Ravi",
        "******9385@icici (RAVI TEJASWI)",
    ):
        assert match(payee, "Ravi Tejaswi"), payee
    assert not match("RAVI KUMAR", "Ravi Tejaswi")
    assert not match("neokred.3809-1234@equitas Ravi Kumar", "Ravi Tejaswi")


async def test_the_surname_comes_from_the_owners_own_email(db, ravi):
    assert await own_money._owner_name(db, ravi.id) == "Ravi Tejaswi"


async def test_without_corroboration_a_same_first_name_stranger_is_not_the_owner(db, sample_user):
    sample_user.name = "Ravi"
    sample_user.email = "r1234@example.com"
    await db.flush()
    name = await own_money._owner_name(db, sample_user.id)
    assert name == "Ravi"
    assert not own_money.is_own_name("RAVI KUMAR", name)


async def test_the_surname_comes_from_a_transfer_the_owner_confirmed(db, sample_user):
    sample_user.name = "Ravi"
    sample_user.email = "r1234@example.com"
    await db.flush()
    await own._accounts(db, sample_user.id)
    row = await finance_service.create_transaction(
        db,
        sample_user.id,
        {
            "amount_minor": 1_000_00,
            "direction": "transfer",
            "occurred_on": datetime(2026, 11, 5).date(),
            "counterparty": "RAVI TEJASWI",
            "title": "Self",
        },
    )
    await finance_service.update_transaction(db, sample_user.id, row, {"title": "Mine"})
    await db.commit()
    assert await own_money._owner_name(db, sample_user.id) == "Ravi Tejaswi"


# --- Fix 3: an own account added after the transfers that name it ---------------

# HDFC's NEFT wording. Its own subject: the recorded model answers by subject, and
# CARD_BILL_NEFT's would be read for this mail (an amount it does not state). Two of the
# owner's accounts are named, so the alert alone proves neither: ••9556 waits for "yours?".
TO_4522 = own._hdfc(
    "hdfc-neft-to-4522",
    "NEFT update for your HDFC Bank A/c",
    "Dear Customer, This is to inform you that an amount of Rs. 50,000.00 has been debited "
    "from your account No. XXXX9556 on 12-11-2026 towards NEFT to your account No. XXXX4522 "
    "(UTR 631800004522).",
    datetime(2026, 11, 12, 5, 0),
    kind="bank_alert",
    amount="Rs. 50,000.00",
    counterparty="account No. XXXX4522",
    occurred_on="2026-11-12",
    reference_id="631800004522",
    title="NEFT to account 4522",
)


async def test_an_account_added_later_recognises_transfers_that_name_it(db, ravi, monkeypatch):
    monkeypatch.setattr(own, "EMAILS", (*own.EMAILS, TO_4522))
    ids = await own._accounts(db, ravi.id, utkarsh=False)
    hdfc = await finance_service.get_account(db, ravi.id, ids["hdfc"])
    hdfc.discovered = True  # the source account still waits for the owner: the row waits too
    await db.commit()
    await own._pass(db, ravi.id, TO_4522)
    (row,) = await _rows(db, ravi.id)
    assert row.direction == "expense" and row.status == "needs_review"

    # An unrelated account with another last4 changes nothing.
    await finance_service.create_account(
        db, ravi.id, {"name": "Other", "kind": "bank", "institution": "Axis Bank", "last4": "7777"}
    )
    (row,) = await _rows(db, ravi.id)
    assert row.direction == "expense" and row.counter_account_id is None

    account = await finance_service.create_account(
        db,
        ravi.id,
        {"name": "HDFC savings", "kind": "bank", "institution": "HDFC Bank", "last4": "4522"},
    )
    await db.commit()
    (row,) = await _rows(db, ravi.id)
    assert row.direction == "transfer" and row.counter_account_id == account.id
    assert row.account_id == ids["hdfc"]

    # Once the owner confirms the source account, the move posts and counts as moved.
    await finance_service.update_account(db, ravi.id, hdfc, {"name": "HDFC Bank"})
    await db.commit()
    (row,) = await _rows(db, ravi.id)
    assert row.status == "posted"
    # ...and its capture is no longer a review item.
    candidates = await db.execute(
        select(FinanceCaptureCandidate.status).where(
            FinanceCaptureCandidate.transaction_id == row.id
        )
    )
    assert set(candidates.scalars()) == {pipeline.AUTO_POSTED}
    month = await own._month(db, ravi.id)
    assert month.spent_minor == 0 and month.moved_minor == 5_000_000


# --- Fix 4: the same card payee is asked once ---------------------------------


async def test_a_card_payee_the_owner_answered_is_not_asked_again(db, ravi, monkeypatch):
    await own._accounts(db, ravi.id, utkarsh=False)
    first = own.UNKNOWN_CARD_DEBIT
    second = own._hdfc(
        "hdfc-billpay-utkarsh-2",
        "Debit alert: BillPay from your HDFC Bank A/c (December)",
        "Dear Customer, Rs.9,000.00 has been debited from account **9556 towards BILLPAY "
        "UTKARSH SMALL FINANCE BANK CREDIT CARD on 08-12-26.",
        datetime(2026, 12, 8, 6, 0),
        kind="bank_alert",
        amount="Rs.9,000.00",
        counterparty="UTKARSH SMALL FINANCE BANK CREDIT CARD",
        occurred_on="2026-12-08",
        title="Utkarsh card bill",
    )
    monkeypatch.setattr(own, "EMAILS", (*own.EMAILS, second))
    await own._pass(db, ravi.id, first)
    (row,) = await _rows(db, ravi.id)
    assert row.status == "needs_review"
    await finance_service.update_transaction(
        db, ravi.id, row, {"direction": "transfer", "status": "posted"}
    )
    await db.commit()

    await own._pass(db, ravi.id, second)
    rows = {r.external_ref: r for r in await _rows(db, ravi.id)}
    assert rows[second.id].status == "posted" and rows[second.id].direction == "transfer"
