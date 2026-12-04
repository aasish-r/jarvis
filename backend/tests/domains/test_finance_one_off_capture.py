"""Capture proposes One-off for an Expense that is clearly a one-time purchase (#515).

Pure rules first, then the extraction field, then the email pipeline with a faked
LLM. The proposal is made once, at creation; the owner's flip is never overwritten.
"""

from datetime import datetime

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import one_off, processor, requeue, tools
from app.domains.finance.capture.extraction import PROMPT_VERSION, EmailExtraction
from tests.domains import finance_email_corpus as corpus
from tests.domains import test_finance_own_money as own
from tests.domains.test_finance_email_pipeline import _own, _rows, _store

# --- Pure threshold rule ------------------------------------------------------

# Median of [10_000_00, 12_000_00, 14_000_00] is 12_000_00; 3x is 36_000_00.
_HISTORY = [1_000_000, 1_200_000, 1_400_000]


def test_outlier_is_at_or_above_three_times_the_median():
    assert one_off.outlier(3_600_000, _HISTORY) is True
    assert one_off.outlier(3_599_999, _HISTORY) is False
    assert one_off.outlier(5_000_000, _HISTORY) is True


def test_outlier_has_a_floor_of_five_thousand_rupees():
    small = [10_000, 20_000, 30_000]  # median Rs.200, 3x is Rs.600
    assert one_off.outlier(499_999, small) is False
    assert one_off.outlier(500_000, small) is True


def test_outlier_needs_three_months_of_spend_and_ignores_empty_ones():
    assert one_off.outlier(9_000_000, [1_000_000, 1_200_000]) is None
    assert one_off.outlier(9_000_000, []) is None
    # Zero and negative (refund-heavy) months do not count as history.
    assert one_off.outlier(9_000_000, [1_000_000, 0, 1_200_000, -50_000, 0, 0]) is None
    assert one_off.outlier(9_000_000, [1_000_000, 0, 1_200_000, -50_000, 1_400_000, 0]) is True


def test_outlier_uses_the_median_of_an_even_count():
    # Median of [100_000, 200_000, 600_000, 700_000] is 400_000; 3x is 1_200_000.
    history = [100_000, 200_000, 600_000, 700_000]
    assert one_off.outlier(1_200_000, history) is True
    assert one_off.outlier(1_199_999, history) is False


# --- Pure kind reading --------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Income tax payment",
        "ADVANCE TAX Q3",
        "Self-assessment tax",
        "Tanishq Jewellery",
        "Jewelry purchase",
        "Kalyan Jewellers",
        "Tuition for term 2",
        "College fee",
        "Semester fees",
        "School fee",
        "University fee",
        "Admission fee",
        "Car down payment",
        "Bike down-payment",
        "Flat downpayment",
    ],
)
def test_kind_words_are_read(text):
    assert one_off.reads_one_time_kind(text) is True


@pytest.mark.parametrize(
    "text",
    ["Taxi to airport", "Tax invoice from Swiggy", "Fuel", "Fee for ATM", None, "Schooling app"],
)
def test_near_misses_are_not_kinds(text):
    assert one_off.reads_one_time_kind(text) is False


def test_kind_is_read_across_every_text():
    assert one_off.reads_one_time_kind("Payment", None, "Tanishq jewellers") is True


# --- Combination --------------------------------------------------------------


def test_kind_wins_over_everything():
    assert one_off.propose_one_off(kind_hit=True, outlier=False, llm_hint=False) is True


def test_the_threshold_beats_the_model():
    assert one_off.propose_one_off(kind_hit=False, outlier=False, llm_hint=True) is False
    assert one_off.propose_one_off(kind_hit=False, outlier=True, llm_hint=False) is True


def test_the_model_only_speaks_when_the_threshold_cannot_judge():
    assert one_off.propose_one_off(kind_hit=False, outlier=None, llm_hint=True) is True
    assert one_off.propose_one_off(kind_hit=False, outlier=None, llm_hint=None) is False
    assert one_off.propose_one_off(kind_hit=False, outlier=None, llm_hint=False) is False


# --- Extraction ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(True, True), (False, False), ("true", True), ("TRUE", True), ("False", False)]
    + [("maybe", None), (None, None), (1, None), ("", None)],
)
def test_extraction_reads_one_off_leniently(raw, expected):
    assert (
        EmailExtraction.model_validate({"kind": "bank_alert", "one_off": raw}).one_off is expected
    )


def test_an_old_stored_extraction_without_the_field_still_parses():
    assert EmailExtraction.model_validate({"kind": "bank_alert"}).one_off is None
    assert PROMPT_VERSION == "email-extract-v3"


# --- Through the email pipeline -----------------------------------------------

_FUEL = "Fuel"


def _debit(id, subject, rupees, received, *, title="Purchase", counterparty="ACME", **llm):
    day = received.strftime("%d-%m-%y")
    return own._hdfc(
        id,
        subject,
        f"Dear Customer, Rs.{rupees:,}.00 has been debited from account **9556 towards "
        f"{counterparty} on {day}.",
        received,
        kind="bank_alert",
        amount=f"Rs.{rupees:,}.00",
        counterparty=counterparty,
        merchant=counterparty,
        occurred_on=received.strftime("%Y-%m-%d"),
        title=title,
        **llm,
    )


def _without_account(email):
    """The same alert with no account digits anywhere: it waits on "which account?"."""
    return corpus.Email(
        **{
            **email.__dict__,
            "body": email.body.replace("from account **9556 ", ""),
            "llm": {**email.llm, "account_last4": None},
        }
    )


async def _history(db, user_id, head_id, amounts):
    """Posted My share spend in the months before November 2026, newest first."""
    for offset, amount in enumerate(amounts, start=1):
        await finance_service.create_transaction(
            db,
            user_id,
            {
                "occurred_on": datetime(2026, 11 - offset, 10).date(),
                "amount_minor": amount,
                "direction": "expense",
                "head_id": head_id,
            },
        )
    await db.commit()


async def _book(db, user_id, *emails):
    await _own(db, user_id, *emails)
    await _store(db, user_id, *emails)
    await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(list(emails)))
    return {row.external_ref: row for row in await _rows(db, user_id)}


@pytest.fixture
async def shopping(db, sample_user):
    heads = await finance_service.ensure_default_heads(db, sample_user.id)
    await db.commit()
    return next(head for head in heads if head.name == "Shopping")


async def test_a_big_expense_against_a_steady_head_is_proposed_one_off(db, sample_user, shopping):
    # Rs.10,000 / 12,000 / 14,000 in Oct, Sep, Aug: median Rs.12,000, 3x is Rs.36,000.
    await _history(db, sample_user.id, shopping.id, [1_000_000, 1_200_000, 1_400_000])
    big = _debit(
        "oo-big", "Debit alert: big buy", 40_000, datetime(2026, 11, 12, 5, 0), head="Shopping"
    )
    rows = await _book(db, sample_user.id, big)
    assert rows["oo-big"].status == "posted"
    assert rows["oo-big"].one_off is True


async def test_a_normal_amount_stays_regular_even_if_the_model_says_one_off(
    db, sample_user, shopping
):
    await _history(db, sample_user.id, shopping.id, [1_000_000, 1_200_000, 1_400_000])
    normal = _debit(
        "oo-normal",
        "Debit alert: usual buy",
        9_000,
        datetime(2026, 11, 12, 5, 0),
        head="Shopping",
        one_off=True,
    )
    rows = await _book(db, sample_user.id, normal)
    assert rows["oo-normal"].one_off is False


async def test_past_one_offs_do_not_inflate_the_baseline(db, sample_user, shopping):
    await _history(db, sample_user.id, shopping.id, [1_000_000, 1_200_000, 1_400_000])
    for row in await _rows(db, sample_user.id):
        if row.amount_minor == 1_400_000:
            row.one_off = True  # leaves Rs.10,000 / 12,000 only: too thin to judge
    await db.commit()
    thin = _debit(
        "oo-thin", "Debit alert: thin", 40_000, datetime(2026, 11, 12, 5, 0), head="Shopping"
    )
    assert (await _book(db, sample_user.id, thin))["oo-thin"].one_off is False


async def test_without_a_head_the_model_hint_decides(db, sample_user):
    hinted = _debit(
        "oo-hint", "Debit alert: hinted", 2_000, datetime(2026, 11, 12, 5, 0), one_off=True
    )
    silent = _debit("oo-silent", "Debit alert: silent", 2_100, datetime(2026, 11, 13, 5, 0))
    rows = await _book(db, sample_user.id, hinted, silent)
    assert rows["oo-hint"].one_off is True
    assert rows["oo-silent"].one_off is False


async def test_a_one_time_kind_is_one_off_with_no_history_and_a_silent_model(db, sample_user):
    tax = _debit(
        "oo-tax",
        "Debit alert: tax",
        30_000,
        datetime(2026, 11, 12, 5, 0),
        title="Income tax",
        counterparty="CBDT",
    )
    assert (await _book(db, sample_user.id, tax))["oo-tax"].one_off is True


async def test_a_refund_is_never_one_off(db, sample_user):
    refund = own._hdfc(
        "oo-refund",
        "Credit alert: refund",
        "Dear Customer, Rs.30,000.00 has been credited to account **9556 as a refund of "
        "Income tax on 12-11-26.",
        datetime(2026, 11, 12, 5, 0),
        kind="bank_alert",
        amount="Rs.30,000.00",
        direction="credit",
        transaction_type="refund",
        counterparty="CBDT",
        occurred_on="2026-11-12",
        title="Income tax refund",
        one_off=True,
    )
    row = (await _book(db, sample_user.id, refund))["oo-refund"]
    assert row.direction == "refund" and row.one_off is False


async def test_a_transfer_is_never_one_off(db, sample_user):
    transfer = _debit(
        "oo-transfer",
        "Debit alert: transfer",
        90_000,
        datetime(2026, 11, 12, 5, 0),
        title="Down payment",
        transaction_type="transfer",
        one_off=True,
    )
    row = (await _book(db, sample_user.id, transfer))["oo-transfer"]
    assert row.direction != "expense" and row.one_off is False


async def test_a_staged_expense_is_proposed_too(db, sample_user):
    low = _debit(
        "oo-staged",
        "Debit alert: unsure",
        60_000,
        datetime(2026, 11, 12, 5, 0),
        title="College fee",
        confidence=0.2,
    )
    row = (await _book(db, sample_user.id, _without_account(low)))["oo-staged"]
    assert row.status == "needs_review" and row.one_off is True


async def test_the_owners_flip_survives_reprocessing(db, sample_user):
    tax = _debit(
        "oo-flip",
        "Debit alert: tax flip",
        30_000,
        datetime(2026, 11, 12, 5, 0),
        title="Income tax",
        counterparty="CBDT",
    )
    llm = corpus.RecordedLLM([tax])
    row = (await _book(db, sample_user.id, tax))["oo-flip"]
    assert row.one_off is True
    await finance_service.update_transaction(db, sample_user.id, row, {"one_off": False})
    await db.commit()
    assert row.user_edited is False  # the flag alone is not a claim

    # Every re-processing path: a reparse of the stored evidence and the requeue.
    await tools.reparse(db, sample_user.id, dry_run=False, llm=llm)
    await requeue.requeue_v2(db, sample_user.id)
    await db.commit()
    rows = await _rows(db, sample_user.id)
    assert [r.one_off for r in rows] == [False]


async def test_an_owner_edited_staged_row_is_never_touched(db, sample_user):
    staged = _debit(
        "oo-edited",
        "Debit alert: unsure edit",
        60_000,
        datetime(2026, 11, 12, 5, 0),
        title="College fee",
        confidence=0.2,
    )
    staged = _without_account(staged)
    llm = corpus.RecordedLLM([staged])
    row = (await _book(db, sample_user.id, staged))["oo-edited"]
    assert row.status == "needs_review" and row.one_off is True
    await finance_service.update_transaction(
        db, sample_user.id, row, {"title": "Fees", "one_off": False}
    )
    await db.commit()
    assert row.user_edited is True

    await tools.reparse(db, sample_user.id, dry_run=False, llm=llm)
    await requeue.requeue_v2(db, sample_user.id)
    await db.commit()
    (after,) = await _rows(db, sample_user.id)
    assert after.one_off is False and after.title == "Fees"
