"""A masked-tail alert's stated balance moves the account it books on (tracker #3).

ICICI names a savings account by a masked three-digit tail ("Account XX947"), never
its last four. ``processor.resolve`` pins such an alert to the owner's one confirmed
ICICI account ending in that tail (``accounts.sole_account``), and the row books
there, but the balance the alert states was dropped: only an alert whose last four
were read could set a balance. So ICICI ••9947 counted ₹0 in Money in bank.

A balance moves the account only when the body itself names it (the tail). An alert
with no digits at all, resolved only because the owner has one account at that bank,
never sets a balance: it could be a FASTag wallet's or another account's balance.

SYNTHETIC fixtures: the amounts and digits are fakes in the shape of ICICI's mail.
"""

from datetime import datetime

from app.domains.finance import service as finance_service
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run


def _icici(id, body, received, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender="ICICI Bank <customernotification@icici.bank.in>",
        subject=f"Transaction alert for your ICICI Bank account ({id})",
        dkim="icici.bank.in",
        received=received,
        body=body,
        llm=corpus._alert(
            kind="bank_alert",
            institution="ICICI Bank",
            account_last4=None,
            occurred_on=received.date().isoformat(),
            **llm,
        ),
    )


TAIL_WITH_BALANCE = _icici(
    "icici-tail-balance",
    "Dear Customer, Your ICICI Bank Account XX947 has been debited with INR 412.71 on "
    "25-Oct-26. Info: AMAZON PAY INDIA. The Available Balance is INR 15,432.10.",
    datetime(2026, 10, 25, 15, 30),
    amount="INR 412.71",
    available_balance="INR 15,432.10",
    merchant="Amazon Pay",
    counterparty="Amazon Pay",
    title="Amazon Pay",
    head="Shopping",
)

NO_DIGITS_WITH_BALANCE = _icici(
    "icici-no-digits-balance",
    "Dear Customer, INR 140.00 has been debited on 03-Dec-26 at Kokapet Toll Plaza. "
    "The available Balance is 1132.00.",
    datetime(2026, 12, 3, 4, 50),
    amount="INR 140.00",
    available_balance="1132.00",
    merchant="Kokapet Toll Plaza",
    counterparty="Kokapet Toll Plaza",
    title="Toll",
)


async def _icici_bank(db, user_id):
    account = await finance_service.create_account(
        db,
        user_id,
        {"name": "ICICI Bank", "kind": "bank", "institution": "ICICI Bank", "last4": "9947"},
    )
    await db.commit()
    return account


async def test_a_masked_tail_alert_sets_the_balance_of_the_account_it_books_on(db, sample_user):
    user_id = sample_user.id
    account = await _icici_bank(db, user_id)
    await _run(
        db, user_id, TAIL_WITH_BALANCE, llm=corpus.RecordedLLM([TAIL_WITH_BALANCE]), own=False
    )
    (row,) = await _rows(db, user_id)
    assert row.account_id == account.id
    await db.refresh(account)
    assert account.balance_minor == 1_543_210
    assert account.balance_as_of is not None


async def test_an_alert_with_no_digits_never_sets_the_sole_accounts_balance(db, sample_user):
    user_id = sample_user.id
    account = await _icici_bank(db, user_id)
    email = NO_DIGITS_WITH_BALANCE
    await _run(db, user_id, email, llm=corpus.RecordedLLM([email]), own=False)
    await db.refresh(account)
    assert account.balance_minor == 0
    assert account.balance_as_of is None
