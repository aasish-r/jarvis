"""Money hygiene: own-money wording, repeated tolls / card bills, and the question backfill.

SYNTHETIC fixtures modelled on the owner's real shapes ("Transfer to payee Car",
a toll seen by both FASTag and UPI, a card bill booked via CRED and via NEFT).
Capture asks instead of counting; rows booked before are asked about once and never
rewritten; the bell cap and ``user_edited`` hold.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import hygiene, own_money, pipeline, processor, requeue
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceImportCursor
from app.domains.finance.review_bell import MAX_MONEY_ITEMS
from app.domains.suggestions.models import Suggestion
from tests.domains import finance_email_corpus as corpus
from tests.domains import test_finance_own_money as own
from tests.domains import test_finance_real_data_gaps as gaps
from tests.domains.test_finance_email_pipeline import _rows, _store

_UPI = "You have done a UPI txn to {}"


def _upi(id, payee, rupees, received, *, vpa="pay@bank", **llm) -> corpus.Email:
    day = received.strftime("%d-%m-%y")
    return own._hdfc(
        id,
        _UPI.format(payee) + f" ({id})",
        f"Dear Customer, Rs.{rupees:,}.00 has been debited from account **9556 to VPA "
        f"{vpa} {payee} on {day}. Your UPI transaction reference number is 6{id[-6:]:0>11}.",
        received,
        kind="upi_alert",
        amount=f"Rs.{rupees:,}.00",
        counterparty=payee,
        merchant=payee,
        occurred_on=received.strftime("%Y-%m-%d"),
        title=f"UPI to {payee}",
        **llm,
    )


CAR_TRANSFER = own._hdfc(
    "hdfc-transfer-car",
    "Debit alert: transfer to payee",
    "Dear Customer, Rs.86,800.00 has been debited from account **9556 towards Transfer to "
    "payee Car on 09-11-26.",
    datetime(2026, 11, 9, 5, 0),
    kind="bank_alert",
    amount="Rs.86,800.00",
    counterparty="Transfer to payee Car",
    occurred_on="2026-11-09",
    title="Transfer to payee Car",
)
TOLL_UPI = _upi(
    "hdfc-upi-toll-000001", "DUKKAVANIPALEM TOLL PLAZA", 45, datetime(2026, 11, 10, 6, 0)
)
TOLL_UPI_OTHER = _upi(
    "hdfc-upi-toll-000002", "DUKKAVANIPALEM TOLL PLAZA", 70, datetime(2026, 11, 10, 6, 5)
)
TOLL_UPI_NEXT_DAY = _upi(
    "hdfc-upi-toll-000003", "DUKKAVANIPALEM TOLL PLAZA", 45, datetime(2026, 11, 11, 0, 20)
)
TOLL_UPI_TWO_DAYS = _upi(
    "hdfc-upi-toll-000004", "DUKKAVANIPALEM TOLL PLAZA", 45, datetime(2026, 11, 12, 6, 0)
)
# The return trip: another FASTag charge, same plaza and amount, the next day.
DUKKA_RETURN = gaps._toll(
    "icici-fastag-dukka-return",
    "ICICI Bank FASTag: toll at DukkavanipalemTollPlaza",
    "Dear Customer, Toll transaction of Rs.45.00 has been processed at "
    "DukkavanipalemTollPlaza for TG08BG5569 on 11-11-2026 09:41:02. Transaction ID: "
    "845598765432. Available balance in your FASTag wallet is Rs.1,189.50. - ICICI Bank",
    datetime(2026, 11, 11, 4, 30),
    amount="Rs.45.00",
    merchant="DukkavanipalemTollPlaza",
    occurred_on="2026-11-11",
    occurred_at_text="11-11-2026 09:41:02",
    title="Toll at DukkavanipalemTollPlaza",
)
BILL_NEFT = own._hdfc(
    "hdfc-neft-icici-card-12k",
    "Debit alert: NEFT to your ICICI card",
    "Dear Customer, Rs.12,000.00 has been debited from account **9556 towards NEFT to ICICI "
    "BANK CREDIT CARD XXXXXXXXXXXX8003 on 09-11-26.",
    datetime(2026, 11, 9, 6, 0),
    kind="bank_alert",
    amount="Rs.12,000.00",
    counterparty="ICICI BANK CREDIT CARD XXXXXXXXXXXX8003",
    occurred_on="2026-11-09",
    title="ICICI credit card payment",
)
EMAILS = [
    CAR_TRANSFER,
    gaps.DUKKA,
    TOLL_UPI,
    TOLL_UPI_OTHER,
    TOLL_UPI_NEXT_DAY,
    TOLL_UPI_TWO_DAYS,
    DUKKA_RETURN,
    BILL_NEFT,
    own.CRED_DEBIT,
    own.STRANGER_DEBIT,
]


@pytest.fixture
async def owner(db, sample_user):
    sample_user.name = own.OWNER
    await db.flush()
    return sample_user


async def _pass(db, user_id, *emails):
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM([*EMAILS, *emails]))


async def _before_hygiene(db, user_id, *emails, monkeypatch):
    """Book as the code did before these rules: plain bookings, no backfills."""

    async def plain(db, user_id, record, parsed, **_):
        return await pipeline.book_parsed(db, user_id, record, parsed), parsed.stage_reasons

    async def skip(db, user_id):
        return None

    async def no_related(*_, **__):
        return pipeline.MatchResult(kind="none")

    with monkeypatch.context() as patch:
        patch.setattr(own_money, "book", plain)
        patch.setattr(pipeline, "_find_related_repeat", no_related)
        patch.setattr(own_money, "backfill_once", skip)
        patch.setattr(own_money, "hygiene_once", skip)
        patch.setattr(requeue, "requeue_once", skip)
        await _pass(db, user_id, *emails)


async def _by_ref(db, user_id):
    return {row.external_ref: row for row in await _rows(db, user_id)}


# --- Patterns -----------------------------------------------------------------


def test_the_patterns_read_wording_only():
    assert hygiene.says_moved("Transfer to payee Car")
    assert hygiene.says_moved("Card payment to RVAN Ventures")
    assert not hygiene.says_moved("Pay to payee? no", "Card Cafe")
    assert hygiene.reads_card_bill("CRED Club") and hygiene.reads_card_bill(
        "ICICI BANK CREDIT CARD"
    )
    assert not hygiene.reads_card_bill("CC Avenue", "Credit Card Cafe")
    assert hygiene.reads_toll("DUKKAVANIPALEM TOLL PLAZA") and not hygiene.reads_toll("Swiggy")
    assert hygiene.has_own_money_tag(["upi", "loan"]) and not hygiene.has_own_money_tag(["upi"])


# --- New captures -------------------------------------------------------------


async def test_a_transfer_to_an_unplaced_payee_asks_and_counts_nowhere(db, owner):
    await own._accounts(db, owner.id)
    await _pass(db, owner.id, CAR_TRANSFER)
    (row,) = await _rows(db, owner.id)
    assert row.status == "needs_review" and row.direction == "expense"
    assert (
        row.review_question == "₹86,800 to Transfer to payee Car — spending, family or money moved?"
    )
    assert {o["label"] for o in row.review_options} >= {"Spending", "Moved to my account"}
    month = await own._month(db, owner.id)
    assert month.spent_minor == 0 and month.needs_review_count == 1


async def test_the_owners_answer_to_it_sticks_and_is_never_asked_again(db, owner):
    await own._accounts(db, owner.id)
    await _pass(db, owner.id, CAR_TRANSFER)
    (row,) = await _rows(db, owner.id)
    await finance_service.update_transaction(
        db, owner.id, row, {"direction": "transfer", "status": "posted"}
    )
    await db.commit()
    assert await own_money.raise_hygiene_questions(db, owner.id) == 0
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.status, row.user_edited) == ("transfer", "posted", True)


@pytest.mark.parametrize("order", ["tag_first", "upi_first"])
async def test_a_toll_seen_by_fastag_and_upi_asks_once(db, owner, order):
    await own._accounts(db, owner.id, tag=True)
    first, second = (gaps.DUKKA, TOLL_UPI) if order == "tag_first" else (TOLL_UPI, gaps.DUKKA)
    await _pass(db, owner.id, first)
    await _pass(db, owner.id, second)
    by_ref = await _by_ref(db, owner.id)
    assert by_ref[first.id].status == "posted"
    waiting = by_ref[second.id]
    assert waiting.status == "needs_review"
    assert waiting.review_question.splitlines()[0] == (
        "₹45 to " + (waiting.merchant or "") + " again on 10 Nov — a separate payment?"
    )
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == waiting.id
            )
        )
    ).scalar_one()
    assert candidate.review_reasons == ["possible_duplicate"]

    # "No, same one" (the existing answer) removes the repeat; the toll counts once.
    await finance_service.update_transaction(db, owner.id, waiting, {"duplicate_answer": "same"})
    await db.commit()
    assert [r.external_ref for r in await _rows(db, owner.id)] == [first.id]


@pytest.mark.parametrize("order", ["tag_first", "upi_first"])
async def test_a_toll_seen_by_fastag_and_upi_a_day_apart_asks_once(db, owner, order):
    # The two alerts straddle midnight: FASTag on the 10th, the UPI debit on the 11th.
    assert pipeline.PAIR_WINDOW_DAYS == 1
    await own._accounts(db, owner.id, tag=True)
    first, second = (
        (gaps.DUKKA, TOLL_UPI_NEXT_DAY) if order == "tag_first" else (TOLL_UPI_NEXT_DAY, gaps.DUKKA)
    )
    await _pass(db, owner.id, first)
    await _pass(db, owner.id, second)
    by_ref = await _by_ref(db, owner.id)
    assert by_ref[first.id].status == "posted"
    waiting = by_ref[second.id]
    assert waiting.status == "needs_review"
    assert "a separate payment?" in waiting.review_question
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.transaction_id == waiting.id
            )
        )
    ).scalar_one()
    assert candidate.review_reasons == ["possible_duplicate"]


async def test_a_toll_two_days_apart_is_two_tolls(db, owner):
    await own._accounts(db, owner.id, tag=True)
    await _pass(db, owner.id, gaps.DUKKA, TOLL_UPI_TWO_DAYS)
    rows = await _rows(db, owner.id)
    assert len(rows) == 2 and all(row.status == "posted" for row in rows)


async def test_a_fastag_return_trip_the_next_day_is_not_a_duplicate(db, owner):
    await own._accounts(db, owner.id, tag=True)
    await _pass(db, owner.id, gaps.DUKKA, DUKKA_RETURN)
    rows = await _rows(db, owner.id)
    assert len(rows) == 2 and all(row.status == "posted" for row in rows)


async def test_a_different_amount_a_day_apart_is_a_different_toll(db, owner):
    other = _upi(
        "hdfc-upi-toll-000005", "DUKKAVANIPALEM TOLL PLAZA", 70, datetime(2026, 11, 11, 0, 20)
    )
    await own._accounts(db, owner.id, tag=True)
    await _pass(db, owner.id, gaps.DUKKA, other)
    rows = await _rows(db, owner.id)
    assert len(rows) == 2 and all(row.status == "posted" for row in rows)


async def test_a_different_amount_is_a_different_toll(db, owner):
    await own._accounts(db, owner.id, tag=True)
    await _pass(db, owner.id, gaps.DUKKA, TOLL_UPI_OTHER)
    rows = await _rows(db, owner.id)
    assert len(rows) == 2 and all(row.status == "posted" for row in rows)


async def test_a_card_bill_via_cred_and_via_the_bank_asks_once(db, owner):
    await own._accounts(db, owner.id)
    cred = own.CRED_DEBIT
    twin = corpus.Email(**{**cred.__dict__, "id": "hdfc-upi-cred-12k"})  # same 12,000
    await _pass(db, owner.id, twin)
    await _pass(db, owner.id, BILL_NEFT)
    by_ref = await _by_ref(db, owner.id)
    assert by_ref[twin.id].status == "posted"
    assert by_ref[BILL_NEFT.id].status == "needs_review"
    assert "a separate payment?" in by_ref[BILL_NEFT.id].review_question


async def test_a_card_bill_a_day_apart_asks_once(db, owner):
    # The CRED debit is the 8th, BILL_NEFT the 9th: one day apart pairs, as it always did.
    twin = corpus.Email(**{**own.CRED_DEBIT.__dict__, "id": "hdfc-upi-cred-12k"})
    await own._accounts(db, owner.id)
    await _pass(db, owner.id, twin)
    await _pass(db, owner.id, BILL_NEFT)
    by_ref = await _by_ref(db, owner.id)
    assert by_ref[twin.id].status == "posted"
    assert by_ref[BILL_NEFT.id].status == "needs_review"
    assert "a separate payment?" in by_ref[BILL_NEFT.id].review_question


async def test_a_stranger_is_still_just_spending(db, owner):
    await own._accounts(db, owner.id)
    await _pass(db, owner.id, own.STRANGER_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.status == "posted" and row.direction == "expense"


# --- Rows booked before: asked about once, never rewritten ---------------------


async def test_existing_rows_are_asked_about_not_rewritten(db, owner, monkeypatch):
    await own._accounts(db, owner.id, tag=True)
    await _before_hygiene(
        db,
        owner.id,
        CAR_TRANSFER,
        gaps.DUKKA,
        TOLL_UPI,
        own.STRANGER_DEBIT,
        monkeypatch=monkeypatch,
    )
    rows = await _by_ref(db, owner.id)
    assert all(row.status == "posted" and row.direction == "expense" for row in rows.values())
    before = {ref: (row.direction, row.amount_minor, row.head_id) for ref, row in rows.items()}
    # Capture order, not a tie: the FASTag alert is the older of the two.
    rows[gaps.DUKKA.id].created_at = rows[TOLL_UPI.id].created_at - timedelta(minutes=5)
    await db.commit()

    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM(EMAILS))
    rows = await _by_ref(db, owner.id)
    assert rows[CAR_TRANSFER.id].status == "needs_review"
    assert "money moved?" in rows[CAR_TRANSFER.id].review_question
    # The newer of the pair asks; the original and the stranger stay posted.
    assert rows[gaps.DUKKA.id].status == "posted"
    assert rows[TOLL_UPI.id].status == "needs_review"
    assert "a separate payment?" in rows[TOLL_UPI.id].review_question
    # The hygiene pass lays out both expenses, like a fresh booking does (#545).
    assert "\nThis one: " in rows[TOLL_UPI.id].review_question
    assert "\nEarlier: " in rows[TOLL_UPI.id].review_question
    assert rows[own.STRANGER_DEBIT.id].status == "posted"
    # Nothing was retyped or re-valued.
    assert {
        ref: (row.direction, row.amount_minor, row.head_id) for ref, row in rows.items()
    } == before
    assert not any(row.user_edited for row in rows.values())

    # Idempotent: the marker holds, and running the rules again raises nothing new.
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == owner.id,
                FinanceImportCursor.source == own_money.HYGIENE_SOURCE,
            )
        )
    ).scalar_one()
    assert marker.watermark == own_money.HYGIENE_VERSION
    assert await own_money.raise_hygiene_questions(db, owner.id) == 0


async def test_tagged_rows_ask_and_the_owner_edited_one_is_left_alone(db, owner, monkeypatch):
    await own._accounts(db, owner.id)
    tagged = _upi(
        "hdfc-upi-emi-000003",
        "BAJAJ FINANCE",
        30_000,
        datetime(2026, 11, 5, 5, 0),
        tags=["upi", "loan"],
    )
    edited = _upi(
        "hdfc-upi-emi-000004", "L AND T FINANCE", 27_000, datetime(2026, 11, 6, 5, 0), tags=["loan"]
    )
    plain = _upi("hdfc-upi-tea-000005", "TEA STALL", 40, datetime(2026, 11, 6, 6, 0), tags=["upi"])
    emails = [tagged, edited, plain]
    await _before_hygiene(db, owner.id, *emails, monkeypatch=monkeypatch)
    rows = await _by_ref(db, owner.id)
    await finance_service.update_transaction(db, owner.id, rows[edited.id], {"title": "My loan"})
    await db.commit()

    assert await own_money.raise_hygiene_questions(db, owner.id) == 1
    rows = await _by_ref(db, owner.id)
    assert rows[tagged.id].status == "needs_review"
    assert rows[edited.id].status == "posted" and rows[edited.id].user_edited
    assert rows[plain.id].status == "posted"


async def test_the_bell_never_floods_when_many_rows_ask(db, owner, monkeypatch):
    await own._accounts(db, owner.id)
    emails = [
        _upi(
            f"hdfc-upi-card-{n:06d}",
            f"CARD PAYMENT TO VENDOR{n}",
            100 + n,
            datetime(2026, 11, 1 + n, 5, 0),
        )
        for n in range(6)
    ]
    await _before_hygiene(db, owner.id, *emails, monkeypatch=monkeypatch)
    assert await own_money.raise_hygiene_questions(db, owner.id) == 6
    await db.commit()
    pending = (
        (
            await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == owner.id,
                    Suggestion.type == "finance_review",
                    Suggestion.status == "pending",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(pending) == MAX_MONEY_ITEMS
    assert {item.parsed_data["queue_remaining"] for item in pending} == {6 - MAX_MONEY_ITEMS}
