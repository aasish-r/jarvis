"""Cashback is recognised on a card credit and credited to its card (#527).

Pure detector first; capture, spending, API and backfill seams are added below.
"""

import pytest

from app.domains.finance.capture import cashback

# --- Pure detector ------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Dear Customer, Cashback of Rs.250.00 has been credited to your HDFC Bank Credit Card "
        "XX1234 on 12-11-2026.",
        "Dear Customer, We have credited INR 150.00 to your ICICI Bank Credit Card XX5678 "
        "towards cashback.",
        "Rs 500 credited to your card ending 1234 on redemption of 2,000 reward points.",
        "Dear Customer, Rs.500.00 has been credited to your Credit Card XX1234 on redeeming "
        "your reward points.",
        "Dear Cardmember, Annual fee of Rs. 2,500 + GST reversed on your Credit Card XX1234.",
        "Your membership fee reversal of INR 499 has been processed on your card XX5678.",
        "Joining fee of Rs.1,000 has been waived and credited to your Credit Card XX1234.",
        "Renewal fee of INR 999 has been refunded to your ICICI Bank Credit Card XX5678.",
    ],
)
def test_says_cashback_when_the_credit_itself_is_cashback_a_redemption_or_a_fee_reversal(body):
    assert cashback.says_cashback(body) is True


@pytest.mark.parametrize(
    "body",
    [
        "Refund of Rs 799 from AMAZON credited to card XX1234.",
        "Refund of Rs 799 from AMAZON credited to card XX1234. Get 5% cashback with the "
        "Amazon Pay ICICI card.",
        "Refund of Rs 799 from AMAZON credited to card XX1234. Earn up to 10% cashback on "
        "every spend.",
        "Dear Customer, Payment of INR 15,000.00 has been received on your ICICI Bank Credit "
        "Card Account XX8003.",
        "Cashback offer: spend Rs 5,000 this month and get Rs 250 cashback credited to your "
        "card XX1234.",
        "Rs 799 credited to your card XX1234 as a refund. Beware: we will never ask for your "
        "OTP to get cashback credited or a fee reversed.",
        "Rs 799 credited to your card XX1234 as a refund for your order.",
        "An annual fee of Rs. 2,500 + GST has been charged to your Credit Card XX1234.",
        "",
        None,
    ],
)
def test_says_cashback_is_false_for_refunds_offers_payments_and_boilerplate(body):
    assert cashback.says_cashback(body) is False


# --- Capture through the email pipeline ---------------------------------------

from datetime import datetime  # noqa: E402

from app.domains.finance import service as finance_service  # noqa: E402
from app.domains.finance.capture import processor  # noqa: E402
from tests.domains import finance_email_corpus as corpus  # noqa: E402
from tests.domains.test_finance_email_pipeline import _own, _rows, _store  # noqa: E402


def _card(id, subject, body, received, *, direction="credit", **llm):
    return corpus.Email(
        id=id,
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=subject,
        dkim="hdfcbank.bank.in",
        received=received,
        body=body,
        llm=corpus._alert(
            kind="card_alert",
            direction=direction,
            institution="HDFC Bank",
            account_last4="1234",
            occurred_on=received.strftime("%Y-%m-%d"),
            **llm,
        ),
    )


CASHBACK_CREDIT = _card(
    "cb-credit",
    "Cashback credited to your HDFC Bank Credit Card",
    "Dear Customer, Cashback of Rs.250.00 has been credited to your HDFC Bank Credit Card "
    "XX1234 on 12-11-2026.",
    datetime(2026, 11, 12, 5, 0),
    amount="Rs.250.00",
    transaction_type="refund",
    title="Cashback",
    head="Shopping",
)
CASHBACK_TYPED_INCOME = _card(
    "cb-income",
    "Reward points redeemed on your HDFC Bank Credit Card",
    "Dear Customer, Rs.500.00 has been credited to your HDFC Bank Credit Card XX1234 on "
    "redemption of your reward points on 13-11-2026.",
    datetime(2026, 11, 13, 5, 0),
    amount="Rs.500.00",
    transaction_type="income",
    title="Reward redemption",
)
PLAIN_REFUND = _card(
    "cb-refund",
    "Refund credited to your HDFC Bank Credit Card",
    "Dear Customer, Refund of Rs.799.00 from AMAZON has been credited to your HDFC Bank "
    "Credit Card XX1234 on 14-11-2026.",
    datetime(2026, 11, 14, 5, 0),
    amount="Rs.799.00",
    transaction_type="refund",
    merchant="AMAZON",
    counterparty="AMAZON",
    title="Amazon refund",
)
CASHBACK_DEBIT = _card(
    "cb-debit",
    "Alert : Update on your HDFC Bank Credit Card",
    "Dear Customer, Rs.1,200.00 was spent on your HDFC Bank Credit Card XX1234 at SWIGGY "
    "on 15-11-2026. Cashback coming your way on this spend.",
    datetime(2026, 11, 15, 5, 0),
    direction="debit",
    amount="Rs.1,200.00",
    transaction_type="expense",
    merchant="SWIGGY",
    counterparty="SWIGGY",
    title="Swiggy",
)


async def _book(db, user_id, *emails):
    await _own(db, user_id, *emails)
    await _store(db, user_id, *emails)
    await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(list(emails)))
    return {row.external_ref: row for row in await _rows(db, user_id)}


async def _card_account_id(db, user_id):
    accounts = await finance_service.list_accounts(db, user_id)
    return next(a.id for a in accounts if a.kind == "credit_card")


async def test_a_cashback_credit_books_a_refund_flagged_on_its_card_with_no_head(db, sample_user):
    await finance_service.ensure_default_heads(db, sample_user.id)
    await db.commit()
    rows = await _book(db, sample_user.id, CASHBACK_CREDIT, CASHBACK_TYPED_INCOME)
    for key in ("cb-credit", "cb-income"):
        row = rows[key]
        assert (row.status, row.direction, row.cashback, row.review_question) == (
            "posted",
            "refund",
            True,
            None,
        )
        assert row.head_id is None
        assert row.account_id == await _card_account_id(db, sample_user.id)


async def test_a_plain_card_refund_is_not_cashback(db, sample_user):
    row = (await _book(db, sample_user.id, PLAIN_REFUND))["cb-refund"]
    assert (row.direction, row.cashback) == ("refund", False)


async def test_a_debit_with_cashback_wording_stays_an_expense(db, sample_user):
    row = (await _book(db, sample_user.id, CASHBACK_DEBIT))["cb-debit"]
    assert (row.direction, row.cashback) == ("expense", False)


# --- Spending math ------------------------------------------------------------

from datetime import date  # noqa: E402


@pytest.fixture
async def spend(db, sample_user):
    """Rs.1,000 Expense in Head A, a Rs.100 cashback on the card, a Rs.50 Expense
    with no Head — all in November 2026."""
    head_a = await finance_service.create_head(db, sample_user.id, "Head A")
    month = {"occurred_on": date(2026, 11, 10)}
    await finance_service.create_transaction(
        db,
        sample_user.id,
        {**month, "amount_minor": 100_000, "direction": "expense", "head_id": head_a.id},
    )
    await finance_service.create_transaction(
        db, sample_user.id, {**month, "amount_minor": 5_000, "direction": "expense"}
    )
    # A backfilled row may still carry an old Head: exclusion is by the flag.
    cash = await finance_service.create_transaction(
        db,
        sample_user.id,
        {
            **month,
            "amount_minor": 10_000,
            "direction": "refund",
            "head_id": head_a.id,
            "cashback": True,
        },
    )
    await db.commit()
    return head_a, cash


async def test_cashback_lowers_total_spent_everywhere(db, sample_user, spend):
    day = date(2026, 11, 20)
    total, _ = await finance_service.month_spend(db, sample_user.id, day)
    assert total == 95_000
    month = await finance_service.month_cash_flow(db, sample_user.id, month="2026-11")
    assert month.spent_minor == 95_000
    trend = await finance_service.trends(db, sample_user.id, months=2, as_of=day)
    assert trend.current_month_total_minor == 95_000
    assert trend.total[-1].total_minor == 95_000


async def test_cashback_belongs_to_no_head(db, sample_user, spend):
    head_a, _ = spend
    day = date(2026, 11, 20)
    month = await finance_service.month_cash_flow(db, sample_user.id, month="2026-11")
    assert {row.name: row.spent_minor for row in month.by_head} == {
        "Head A": 100_000,
        "Not sorted yet": 5_000,
    }
    _, heads = await finance_service.spending_by_head(db, sample_user.id, day)
    assert {row.name: row.total_minor for row in heads} == {
        "Head A": 100_000,
        "Not sorted yet": 5_000,
    }
    trend = await finance_service.trends(db, sample_user.id, months=2, as_of=day)
    assert {row.name: row.total_minor for row in trend.by_head} == {
        "Head A": 100_000,
        "Not sorted yet": 5_000,
    }


async def test_a_head_filtered_trend_excludes_cashback(db, sample_user, spend):
    head_a, _ = spend
    day = date(2026, 11, 20)
    filtered = await finance_service.trends(
        db, sample_user.id, months=2, as_of=day, head_id=head_a.id
    )
    assert filtered.current_month_total_minor == 100_000
    unsorted = await finance_service.trends(
        db, sample_user.id, months=2, as_of=day, head_id=finance_service.NO_HEAD
    )
    assert unsorted.current_month_total_minor == 5_000


async def test_the_head_filtered_feed_total_agrees_with_the_head(db, sample_user, spend):
    head_a, cash = spend
    count, net = await finance_service.transaction_summary(db, sample_user.id, head_id=head_a.id)
    assert (count, net) == (1, 100_000)
    _, everything = await finance_service.transaction_summary(db, sample_user.id)
    assert everything == 95_000


async def test_the_head_baseline_excludes_cashback(db, sample_user, spend):
    head_a, _ = spend
    history = await finance_service.head_monthly_spend(
        db, sample_user.id, head_a.id, date(2026, 12, 5), 2
    )
    assert history == [0, 100_000]


# --- Backfill -----------------------------------------------------------------

from sqlalchemy import select  # noqa: E402

from app.domains.finance.capture import own_money  # noqa: E402
from app.domains.finance.capture.models import FinanceImportCursor  # noqa: E402
from app.domains.finance.models import FinanceTransaction  # noqa: E402


async def _columns(db, row) -> dict:
    await db.refresh(row)
    return {c.key: getattr(row, c.key) for c in FinanceTransaction.__table__.columns}


async def _forget_flags(db, user_id):
    """Rows as they were before #527: no flag, and the backfill never ran."""
    for row in await _rows(db, user_id):
        row.cashback = False
    for marker in (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.source == own_money.CASHBACK_SOURCE
            )
        )
    ).scalars():
        await db.delete(marker)
    await db.commit()


async def test_backfill_flags_old_cashback_refunds_and_nothing_else(db, sample_user):
    rows = await _book(db, sample_user.id, CASHBACK_CREDIT, PLAIN_REFUND, CASHBACK_DEBIT)
    await _forget_flags(db, sample_user.id)
    edited = rows["cb-credit"]
    before = {key: await _columns(db, row) for key, row in rows.items()}

    assert await own_money.flag_existing_cashback(db, sample_user.id) == 1
    await db.commit()

    after = {key: await _columns(db, row) for key, row in rows.items()}
    assert after["cb-credit"]["cashback"] is True
    assert after["cb-refund"]["cashback"] is False and after["cb-debit"]["cashback"] is False
    for key in rows:  # only the flag moved, on the one row
        assert {**after[key], "cashback": None} == {**before[key], "cashback": None}
    assert edited.head_id is None


async def test_backfill_leaves_an_owner_edited_row_alone(db, sample_user):
    rows = await _book(db, sample_user.id, CASHBACK_CREDIT)
    await _forget_flags(db, sample_user.id)
    rows["cb-credit"].user_edited = True
    await db.commit()
    assert await own_money.flag_existing_cashback(db, sample_user.id) == 0
    assert rows["cb-credit"].cashback is False


async def test_backfill_runs_once_per_owner(db, sample_user):
    rows = await _book(db, sample_user.id, CASHBACK_CREDIT)
    await _forget_flags(db, sample_user.id)
    await own_money.cashback_once(db, sample_user.id)
    assert rows["cb-credit"].cashback is True
    rows["cb-credit"].cashback = False  # the owner switched it off afterwards
    await db.commit()
    await own_money.cashback_once(db, sample_user.id)
    assert rows["cb-credit"].cashback is False
