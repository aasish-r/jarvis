"""A FASTag toll alert's stated balance is the tag's balance in Money.

ICICI prints the tag's balance under every toll ("The available Balance is
1122.00." / "Available balance: ₹ 572.00"), but capture only ever let a bank
account take an alert's balance, so the FASTag wallet stayed at "Set balance".
Now the issuer's own toll or recharge alert states the wallet's balance as of
when it arrived, and the wallet read (``wallets.current_balances``) counts a row
only when its own mail arrived after that, so the toll the balance is printed
under is never subtracted twice, whatever order the mail is read in.

Bodies are ICICI's two real formats (the older sentence form and the newer
labelled form, Dec 2026); amounts and times are as written in those alerts.
"""

from datetime import datetime

from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance import wallets
from app.domains.finance.models import FinanceAccount
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run

SUBJECT = "ICICI Bank FASTag transaction alert"


def _toll(id, body, received, *, amount, balance, plaza, occurred_on, at) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender="ICICI Bank <services@icici.bank.in>",
        subject=f"{SUBJECT} ({id})",
        dkim="icici.bank.in",
        received=received,
        body=body,
        llm=corpus._alert(
            kind="bank_alert",
            institution="ICICI Bank",
            account_last4=None,
            amount=amount,
            available_balance=balance,
            merchant=plaza,
            counterparty=plaza,
            title="Toll",
            tags=["fastag", "toll", "car"],
            occurred_on=occurred_on,
            occurred_at_text=at,
        ),
    )


# The newer labelled form (13 Dec 2026, 05:22 pm IST = 11:52 UTC).
LABELLED = _toll(
    "fastag-labelled",
    "Transaction of ₹ 20.00\nICICI Bank FASTag 48199589\nLinked to vehicle: TG08BG5569\n"
    "On: Dec 13, 2026\nAt: 05:22:27 pm\nToll Plaza: Shamirpet\n"
    "Available balance: ₹ 572.00\nTo recharge your FASTag, click here",
    datetime(2026, 12, 13, 11, 55, 59),
    amount="₹ 20.00",
    balance="₹ 572.00",
    plaza="Shamirpet",
    occurred_on="2026-12-13",
    at="05:22:27 pm",
)

# The older sentence form, two tolls the same evening (5 Dec 2026).
EARLIER_SAME_DAY = _toll(
    "fastag-sentence-1",
    "Dear Customer, Your ICICI Bank FASTag linked to Vehicle No. TG08BG5569 has been "
    "debited with 20.00 on 05-12-2026 at 16:06:07 for Toll Charges at Shamirpet toll plaza. "
    "The available Balance is 782.00.",
    datetime(2026, 12, 5, 11, 2, 47),
    amount="20.00",
    balance="782.00",
    plaza="Shamirpet toll plaza",
    occurred_on="2026-12-05",
    at="16:06:07",
)
LATER_SAME_DAY = _toll(
    "fastag-sentence-2",
    "Dear Customer, Your ICICI Bank FASTag linked to Vehicle No. TG08BG5569 has been "
    "debited with 10.00 on 05-12-2026 at 19:55:03 for Toll Charges at Medchal toll plaza. "
    "The available Balance is 772.00.",
    datetime(2026, 12, 5, 16, 40, 33),
    amount="10.00",
    balance="772.00",
    plaza="Medchal toll plaza",
    occurred_on="2026-12-05",
    at="19:55:03",
)


async def _tag(db, user_id) -> FinanceAccount:
    return (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet"
            )
        )
    ).scalar_one()


async def _balance(db, user_id) -> int | None:
    tag = await _tag(db, user_id)
    [balance] = (await wallets.current_balances(db, user_id, [tag])).values()
    return balance


async def test_a_toll_alerts_balance_is_the_tags_balance(db, sample_user):
    uid = sample_user.id
    await _run(db, uid, LABELLED, llm=corpus.RecordedLLM([LABELLED]), own=False)

    [row] = await _rows(db, uid)
    tag = await _tag(db, uid)
    assert (row.account_id, row.amount_minor, row.status) == (tag.id, 2000, "posted")
    assert tag.discovered is False
    # The toll the balance is printed under is already in it: ₹572, never ₹552.
    assert await _balance(db, uid) == 57_200
    response = await wallets.wallets_response(db, uid)
    assert response.wallets[0].balance_minor == 57_200


async def test_the_newest_alert_wins_whatever_order_the_mail_is_read_in(db, sample_user):
    uid = sample_user.id
    # The later toll is read first (capture reads newest first), then the earlier one.
    await _run(db, uid, LATER_SAME_DAY, llm=corpus.RecordedLLM([LATER_SAME_DAY]), own=False)
    await _run(db, uid, EARLIER_SAME_DAY, llm=corpus.RecordedLLM([EARLIER_SAME_DAY]), own=False)

    assert len(await _rows(db, uid)) == 2
    assert await _balance(db, uid) == 77_200


async def test_each_new_alert_restates_the_balance(db, sample_user):
    uid = sample_user.id
    await _run(db, uid, EARLIER_SAME_DAY, llm=corpus.RecordedLLM([EARLIER_SAME_DAY]), own=False)
    assert await _balance(db, uid) == 78_200
    await _run(db, uid, LATER_SAME_DAY, llm=corpus.RecordedLLM([LATER_SAME_DAY]), own=False)
    assert await _balance(db, uid) == 77_200
    await _run(db, uid, LABELLED, llm=corpus.RecordedLLM([LABELLED]), own=False)
    assert await _balance(db, uid) == 57_200


async def test_a_row_after_the_alert_still_moves_the_balance(db, sample_user):
    uid = sample_user.id
    await _run(db, uid, LATER_SAME_DAY, llm=corpus.RecordedLLM([LATER_SAME_DAY]), own=False)
    tag = await _tag(db, uid)
    # A toll typed by hand the next day, with no alert of its own.
    await finance_service.create_transaction(
        db,
        uid,
        {
            "occurred_on": datetime(2026, 12, 6).date(),
            "amount_minor": 5_000,
            "direction": "expense",
            "account_id": tag.id,
            "title": "Toll",
        },
    )
    await db.commit()
    assert await _balance(db, uid) == 72_200
