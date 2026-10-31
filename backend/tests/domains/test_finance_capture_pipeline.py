"""Evidence-first phone capture pipeline (#331).

Phone-only v1: the paired Android device uploads notifications/SMS; the pipeline
stores encrypted evidence, parses deterministically, dedupes and books/stages.
No test touches the network or a model.
"""

from datetime import date, datetime

from sqlalchemy import func, select

from app.core.effects import begin_effects, drain_effects
from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceTransaction

SPEND_DAY = date(2026, 10, 26)
RECEIVED = datetime(2026, 10, 26, 14, 0, 0)


async def _account(db, user_id, last4: str, *, kind="credit_card", name="Infinia"):
    return await finance_service.create_account(
        db, user_id, {"name": name, "kind": kind, "last4": last4, "balance_minor": 0}
    )


async def _seed_heads(db, user_id) -> None:
    await finance_service.list_heads(db, user_id)


async def _count(db, user_id, model, *clauses) -> int:
    statement = select(func.count()).select_from(model).where(model.user_id == user_id, *clauses)
    return int((await db.execute(statement)).scalar_one())


def _capture(
    *,
    source: str = "sms",
    sender: str = "HDFCBK",
    external_id: str = "device-mail-1",
    title: str | None = None,
    body: str,
    received_at: datetime = RECEIVED,
) -> pipeline.RawCapture:
    return pipeline.RawCapture(
        source=source,
        external_message_id=external_id,
        sender=sender,
        subject=title,
        body=body,
        received_at=received_at,
    )


async def _ingest(db, user_id, capture: pipeline.RawCapture):
    begin_effects()
    outcome = await pipeline.ingest_device_capture(db, user_id, capture)
    return outcome, drain_effects()


HDFC_DEBIT = (
    "Rs 6,000.00 spent on your HDFC Bank Infinia card ending 2210 at CAR SERVICE on 26-10-26."
)


async def test_trusted_complete_sms_auto_books_one_expense(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    outcome, effects = await _ingest(db, user_id, _capture(body=HDFC_DEBIT))

    assert outcome.status == "auto_posted"
    assert outcome.transaction_id
    assert len(effects) == 1
    assert await _count(db, user_id, FinanceTransaction) == 1
    source = (
        await db.execute(select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == user_id))
    ).scalar_one()
    assert source.source == "sms"
    assert decrypt_body(source.raw_body_encrypted) == HDFC_DEBIT


async def test_ambiguous_notification_stages_evidence_and_no_ledger_row(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    outcome, _ = await _ingest(
        db,
        user_id,
        _capture(
            source="phone",
            sender="com.google.android.apps.nbu.paisa.user",
            external_id="device-notification-1",
            title="Payment successful",
            body="You paid ₹250.00 to Swiggy on 31 Oct 2026 via Google Pay.",
            received_at=datetime(2026, 10, 31, 9, 0, 0),
        ),
    )

    assert outcome.status == "staged"
    candidate = await pipeline.get_candidate(db, user_id, outcome.candidate_id)
    assert candidate is not None
    assert candidate.kind == "expense"
    assert candidate.amount_minor == 25_000
    assert await _count(db, user_id, FinanceTransaction) == 0
    assert await _count(db, user_id, FinanceCaptureCandidate) == 1


async def test_retried_upload_is_idempotent(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    first, _ = await _ingest(db, user_id, _capture(body=HDFC_DEBIT))
    second, _ = await _ingest(db, user_id, _capture(body=HDFC_DEBIT))

    assert first.status == "auto_posted"
    assert second.duplicate is True
    assert second.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_strong_duplicate_merges_and_never_double_counts(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    await _ingest(db, user_id, _capture(body=HDFC_DEBIT))
    duplicate, _ = await _ingest(
        db,
        user_id,
        _capture(
            external_id="device-mail-2",
            body=HDFC_DEBIT,
        ),
    )

    assert duplicate.status == "merged"
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_medium_duplicate_is_staged_for_a_human(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    await _ingest(db, user_id, _capture(body=HDFC_DEBIT))
    possible_duplicate, _ = await _ingest(
        db,
        user_id,
        _capture(
            external_id="device-mail-3",
            body="Rs 6,000.00 spent on your HDFC Bank Infinia card ending 2210 at UBER on 26-10-26.",
        ),
    )

    assert possible_duplicate.status == "staged"
    candidate = await pipeline.get_candidate(db, user_id, possible_duplicate.candidate_id)
    assert candidate is not None
    assert "duplicate" in (candidate.note or "").lower()
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_review_accept_materialises_and_ignore_never_books(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    staged, _ = await _ingest(
        db,
        user_id,
        _capture(
            source="phone",
            sender="com.google.android.apps.nbu.paisa.user",
            external_id="device-notification-2",
            title="Payment successful",
            body="You paid ₹250.00 to Swiggy on 31 Oct 2026 via Google Pay.",
            received_at=datetime(2026, 10, 31, 9, 0, 0),
        ),
    )
    candidate, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, head_name="Dining"
    )
    assert candidate.status == "approved"
    assert transaction is not None
    assert transaction.amount_minor == 25_000
    assert await _count(db, user_id, FinanceTransaction) == 1

    ignored, _ = await _ingest(
        db,
        user_id,
        _capture(
            external_id="device-sms-ignore-1",
            body="Rs 700.00 spent on your HDFC Bank card at UBER on 27-10-26.",
        ),
    )
    ignored_candidate = await pipeline.ignore_candidate(db, user_id, ignored.candidate_id)
    assert ignored_candidate.status == "ignored"
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_accept_rechecks_and_merges_a_now_strong_duplicate(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    account = await _account(db, user_id, "2210")

    await _ingest(db, user_id, _capture(body=HDFC_DEBIT))
    staged, _ = await _ingest(
        db,
        user_id,
        _capture(
            external_id="device-mail-4",
            body="Rs 6,000.00 spent on your HDFC Bank Infinia card ending 2210 at UBER on 26-10-26.",
        ),
    )
    existing = await finance_service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": SPEND_DAY,
            "amount_minor": 600_000,
            "my_share_minor": 600_000,
            "account_id": account.id,
            "merchant": "UBER",
        },
    )

    candidate, transaction = await pipeline.accept_candidate(db, user_id, staged.candidate_id)

    assert candidate.status == "merged"
    assert transaction is not None and transaction.id == existing.id
    assert await _count(db, user_id, FinanceTransaction) == 2


async def test_accept_direction_is_applied_before_matching(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    account = await _account(db, user_id, "2210")
    await finance_service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": SPEND_DAY,
            "amount_minor": 120_000,
            "my_share_minor": 120_000,
            "account_id": account.id,
            "merchant": "TOIT",
        },
    )
    staged, _ = await _ingest(
        db,
        user_id,
        _capture(
            external_id="device-unknown-1",
            body=(
                "Rs 1,200.00 credited to your HDFC Bank credit card ending 2210 "
                "at TOIT on 26-10-26."
            ),
        ),
    )
    assert staged.status == "staged"

    _, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, direction="income"
    )

    assert transaction is not None
    assert transaction.direction == "income"
    assert await _count(db, user_id, FinanceTransaction) == 2


async def test_card_bill_transfer_never_counts_as_spending(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "5678", kind="bank", name="SBI")

    outcome, _ = await _ingest(
        db,
        user_id,
        _capture(
            sender="AXISBK",
            body=(
                "Rs 18,400.00 debited from A/c XX5678 towards your Axis Bank "
                "Credit Card on 28-10-2026."
            ),
        ),
    )

    row = (
        await db.execute(select(FinanceTransaction).where(FinanceTransaction.user_id == user_id))
    ).scalar_one()
    assert outcome.status == "auto_posted"
    assert row.direction == "transfer"
