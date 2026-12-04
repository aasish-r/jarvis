"""A bank's daily balance notice moves the account's balance (no model call).

HDFC mails "The available balance in your account ending XX9556 is Rs. INR
1,06,621.62 as of 03-DEC-26." every day. It used to be read by the model as
``other`` and dropped, so the bank balance (and Available) stayed months stale.
"""

from datetime import date, datetime

from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import balance_notice, evidence, gmail_client, processor
from app.domains.finance.capture.models import FinanceImportCursor, FinanceSourceRecord
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus

HDFC = "hdfcbank.bank.in"


def _notice_body(amount: str = "1,06,621.62", day: str = "03-DEC-26", last4: str = "9556") -> str:
    return (
        "Dear Customer, Greetings from HDFC Bank! The available balance in your account "
        f"ending XX{last4} is Rs. INR {amount} as of {day}. The balance in the account does "
        "not include the uncleared cheque amount, if any. For real-time balance updates, "
        "call us at 1800 270 3333. Thank you for banking with us! Warm Regards, HDFC Bank"
    )


def _email(email_id: str, body: str, received: datetime) -> gmail_client.FetchedEmail:
    return gmail_client.FetchedEmail(
        message_id=email_id,
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject="View: Account update for your HDFC Bank A/c",
        received_at=received,
        body_text=body,
        dkim_domain=HDFC,
    )


async def _account(db, user_id, *, discovered=False):
    account = await finance_service.create_account(
        db,
        user_id,
        {
            "name": "HDFC Bank",
            "kind": "bank",
            "institution": "HDFC Bank",
            "last4": "9556",
            "balance_minor": 5_447_619,
            "balance_as_of": datetime(2026, 7, 6, 18, 30),
            "discovered": discovered,
        },
    )
    await db.commit()
    return account


async def _pass(db, user_id, *emails):
    for email in emails:
        await evidence.store_email(db, user_id, email)
    await db.commit()
    llm = corpus.RecordedLLM([])  # any model call would fail: code settles a notice
    report = await processor.process_pending(db, user_id, llm=llm)
    assert llm.prompts == []
    return report


# --- reading ------------------------------------------------------------------------


def test_reads_each_wording_hdfc_has_used():
    assert balance_notice.read(_notice_body()) == balance_notice.BalanceNotice(
        last4="9556", balance_minor=10_662_162, as_of=date(2026, 12, 3)
    )
    was = _notice_body(amount="8,352.52", day="23-OCT-25").replace(" is Rs.", " was Rs.")
    assert balance_notice.read(was) == balance_notice.BalanceNotice(
        "9556", 835_252, date(2025, 10, 23)
    )
    older = (
        "Dear Customer, Here is the update on your account balance: As of yesterday, "
        "03-SEP-25 available balance is INR 24,858.40 in your A/c XX9556 Your A/c is at HDFC"
    )
    assert balance_notice.read(older) == balance_notice.BalanceNotice(
        "9556", 2_485_840, date(2025, 9, 3)
    )


def test_a_transaction_alert_or_an_unclear_notice_is_not_a_balance_notice():
    alert = "Rs.500.00 has been debited from a/c **9556 to VPA swiggy@ybl. Avl bal: INR 1,23,456.50"
    assert balance_notice.read(alert) is None
    two = _notice_body() + " " + _notice_body(amount="5.00", last4="1308")
    assert balance_notice.read(two) is None
    overdrawn = _notice_body().replace("1,06,621.62", "2,000.00 Dr")
    assert balance_notice.read(overdrawn) is None


# --- the pass -----------------------------------------------------------------------


async def test_a_notice_sets_a_stale_bank_balance_without_booking(db, sample_user):
    account = await _account(db, sample_user.id)
    await _pass(db, sample_user.id, _email("n1", _notice_body(), datetime(2026, 12, 4, 3, 0)))
    await db.refresh(account)
    assert account.balance_minor == 10_662_162
    # The end of 3 Dec in IST.
    assert account.balance_as_of == datetime(2026, 12, 3, 18, 29, 59)
    record = (await db.execute(select(FinanceSourceRecord))).scalar_one()
    assert record.kind == "balance_notice"
    assert record.parse_note == "Not read: balance notice."
    rows = (await db.execute(select(FinanceTransaction))).scalars().all()
    assert rows == []
    overview = await finance_service.get_overview(db, sample_user.id, as_of=date(2026, 12, 4))
    assert overview.components.money_on_hand_minor == 10_662_162


async def test_an_older_notice_never_regresses_a_newer_balance(db, sample_user):
    account = await _account(db, sample_user.id)
    await _pass(
        db,
        sample_user.id,
        _email("new", _notice_body(), datetime(2026, 12, 4, 3, 0)),
        _email("old", _notice_body("1,31,621.62", "02-DEC-26"), datetime(2026, 12, 3, 3, 0)),
    )
    await db.refresh(account)
    assert account.balance_minor == 10_662_162


async def test_a_notice_never_moves_an_unconfirmed_account_or_creates_one(db, sample_user):
    account = await _account(db, sample_user.id, discovered=True)
    other = _notice_body(last4="4444")
    await _pass(
        db,
        sample_user.id,
        _email("n1", _notice_body(), datetime(2026, 12, 4, 3, 0)),
        _email("n2", other, datetime(2026, 12, 4, 3, 5)),
    )
    await db.refresh(account)
    assert account.balance_minor == 5_447_619
    assert len(await finance_service.list_accounts(db, sample_user.id)) == 1


async def test_notices_dropped_before_this_reader_set_the_balance_once(db, sample_user):
    account = await _account(db, sample_user.id)
    for email_id, day, amount, received in (
        ("a", "02-DEC-26", "1,31,621.62", datetime(2026, 12, 3, 3, 0)),
        ("b", "03-DEC-26", "1,06,621.62", datetime(2026, 12, 4, 3, 0)),
    ):
        assert await evidence.store_email(
            db, sample_user.id, _email(email_id, _notice_body(amount, day), received)
        )
    # As the model left them: ignored as "other".
    for record in (await db.execute(select(FinanceSourceRecord))).scalars():
        record.parse_state = "ignored"
        record.kind = "other"
        record.parse_note = "Not a transaction (other)."
    await db.commit()

    await balance_notice.backfill_once(db, sample_user.id)
    await db.refresh(account)
    assert account.balance_minor == 10_662_162
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.source == balance_notice.BACKFILL_SOURCE
            )
        )
    ).scalar_one()
    assert marker.watermark == balance_notice.BACKFILL_VERSION
    kinds = {r.kind for r in (await db.execute(select(FinanceSourceRecord))).scalars()}
    assert kinds == {"balance_notice"}
