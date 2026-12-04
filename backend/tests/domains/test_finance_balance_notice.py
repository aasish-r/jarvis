"""A bank's daily balance notice moves the account's balance (no model call).

HDFC mails "The available balance in your account ending XX9556 is Rs. INR
1,06,621.62 as of 03-DEC-26." every day. It used to be read by the model as
``other`` and dropped, so the bank balance (and Available) stayed months stale.
"""

from datetime import date, datetime

from sqlalchemy import select

from app.domains.finance import salary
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


# --- salary (#558 AC6) --------------------------------------------------------------


async def _bank(db, user_id, balance_minor, as_of):
    account = await _account(db, user_id)
    account.balance_minor = balance_minor
    account.balance_as_of = as_of
    await db.commit()
    return account


def _notices(*items):
    return [
        _email(f"s{i}", _notice_body(amount, day), received)
        for i, (amount, day, received) in enumerate(items)
    ]


def _n(email_id, amount, day, received):
    return _email(email_id, _notice_body(amount, day), received)


NOV26 = ("28,435.22", "26-NOV-26", datetime(2026, 11, 27, 3, 0))
NOV27 = ("2,75,564.22", "27-NOV-26", datetime(2026, 11, 28, 3, 0))


async def test_an_unexplained_rise_around_payday_is_the_salary(db, sample_user):
    # Prod: ••9556 ₹28,435.22 on 26 Nov -> ₹2,75,564.22 on 27 Nov; payday is 29.
    # Both wait in one pass, and the pass handles the newest first: the payday
    # notice is still measured against the notice before it.
    await _bank(db, sample_user.id, 2_843_522, datetime(2026, 11, 20, 18, 29, 59))
    await _pass(db, sample_user.id, _n("p", *NOV27), _n("q", *NOV26))
    found = await salary.current(db, sample_user.id)
    assert found == salary.Salary(24_712_900, date(2026, 11, 27), False)


async def test_the_salary_is_measured_from_notices_not_an_intraday_balance(db, sample_user):
    # An alert stated ₹1,00,000 mid-day; what counts is the previous notice.
    await _bank(db, sample_user.id, 10_000_000, datetime(2026, 11, 27, 4, 30))
    await _pass(db, sample_user.id, _n("q", *NOV26))
    await _pass(db, sample_user.id, _n("p", *NOV27))
    assert (await salary.current(db, sample_user.id)).amount_minor == 24_712_900


async def test_a_salary_offset_by_booked_debits_the_same_day_is_still_seen(db, sample_user):
    account = await _bank(db, sample_user.id, 5_000_000, datetime(2026, 11, 20, 18, 29, 59))
    await finance_service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 11, 29),
            "amount_minor": 8_500_000,
            "direction": "expense",
            "account_id": account.id,
            "title": "Rent",
        },
    )
    await db.commit()
    await _pass(
        db,
        sample_user.id,
        _n("a", "50,000.00", "28-NOV-26", datetime(2026, 11, 29, 3, 0)),
        _n("b", "65,000.00", "29-NOV-26", datetime(2026, 11, 30, 3, 0)),
    )
    assert await salary.current(db, sample_user.id) == salary.Salary(
        10_000_000, date(2026, 11, 29), False
    )


async def test_a_rise_a_booked_row_explains_is_not_the_salary(db, sample_user):
    account = await _bank(db, sample_user.id, 2_843_522, datetime(2026, 11, 20, 18, 29, 59))
    await finance_service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 11, 27),
            "amount_minor": 24_712_900,
            "direction": "income",
            "account_id": account.id,
            "title": "Refund",
        },
    )
    await db.commit()
    await _pass(db, sample_user.id, _n("q", *NOV26), _n("p", *NOV27))
    assert await salary.current(db, sample_user.id) is None


async def test_a_rise_far_from_payday_or_too_small_is_not_the_salary(db, sample_user):
    await _bank(db, sample_user.id, 2_843_522, datetime(2026, 12, 1, 18, 29, 59))
    await _pass(
        db,
        sample_user.id,
        _n("f0", "28,435.22", "09-DEC-26", datetime(2026, 12, 10, 3, 0)),
        _n("far", "2,75,564.22", "10-DEC-26", datetime(2026, 12, 11, 3, 0)),
    )
    assert await salary.current(db, sample_user.id) is None
    await _pass(
        db,
        sample_user.id,
        _n("s0", "2,70,000.00", "26-DEC-26", datetime(2026, 12, 27, 3, 0)),
        _n("small", "2,80,000.00", "27-DEC-26", datetime(2026, 12, 28, 3, 0)),
    )
    assert await salary.current(db, sample_user.id) is None


async def test_no_previous_notice_means_no_salary(db, sample_user):
    await _bank(db, sample_user.id, 2_843_522, datetime(2026, 11, 26, 18, 29, 59))
    await _pass(db, sample_user.id, _n("p", *NOV27))
    assert await salary.current(db, sample_user.id) is None


async def test_a_stated_salary_yields_only_to_a_later_payday(db, sample_user):
    await salary.record(
        db, sample_user.id, amount_minor=25_000_000, seen_on=date(2026, 11, 30), stated=True
    )
    await _bank(db, sample_user.id, 2_843_522, datetime(2026, 11, 20, 18, 29, 59))
    await _pass(db, sample_user.id, _n("q", *NOV26), _n("p", *NOV27))
    assert (await salary.current(db, sample_user.id)).stated is True
    await _pass(
        db,
        sample_user.id,
        _n("a", "2,70,000.00", "28-DEC-26", datetime(2026, 12, 28, 3, 0)),
        _n("b", "5,20,000.00", "29-DEC-26", datetime(2026, 12, 30, 3, 0)),
    )
    assert await salary.current(db, sample_user.id) == salary.Salary(
        25_000_000, date(2026, 12, 29), False
    )


async def test_the_v2_backfill_learns_the_salary_from_notices_v1_already_read(db, sample_user):
    account = await _bank(db, sample_user.id, 10_662_162, datetime(2026, 12, 3, 18, 29, 59))
    for email in (_n("q", *NOV26), _n("p", *NOV27)):
        assert await evidence.store_email(db, sample_user.id, email)
    # One as the model left it, one as v1 (or the live path) relabelled it.
    records = (
        (await db.execute(select(FinanceSourceRecord).order_by(FinanceSourceRecord.received_at)))
        .scalars()
        .all()
    )
    for record, kind in zip(records, ("other", "balance_notice"), strict=True):
        record.parse_state = "ignored"
        record.kind = kind
    db.add(
        FinanceImportCursor(
            user_id=sample_user.id, source=balance_notice.BACKFILL_SOURCE, watermark="v1"
        )
    )
    await db.commit()
    await balance_notice.backfill_once(db, sample_user.id)
    await db.refresh(account)
    assert account.balance_minor == 10_662_162  # the newest still wins
    assert await salary.current(db, sample_user.id) == salary.Salary(
        24_712_900, date(2026, 11, 27), False
    )
