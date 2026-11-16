"""Evidence-first capture pipeline core (#331, source-agnostic since #351).

Source adapters hand the core a parsed candidate plus raw evidence; the core
stores encrypted evidence, dedupes and books/stages. These tests drive it with a
hand-built candidate from source ``gmail``. No test touches the network or a
model.
"""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceTransaction
from tests.domains.finance_capture_fixtures import SPEND_DAY, ingest, parsed

BODY = "Rs 6,000.00 spent on your card ending 2210 at CAR SERVICE on 26-10-26."


async def _account(db, user_id, last4: str, *, kind="credit_card", name="Infinia"):
    return await finance_service.create_account(
        db, user_id, {"name": name, "kind": kind, "last4": last4, "balance_minor": 0}
    )


async def _seed_heads(db, user_id) -> None:
    await finance_service.list_heads(db, user_id)


async def _count(db, user_id, model, *clauses) -> int:
    statement = select(func.count()).select_from(model).where(model.user_id == user_id, *clauses)
    return int((await db.execute(statement)).scalar_one())


POSTED = (FinanceTransaction.status == "posted", FinanceTransaction.deleted_at.is_(None))
IN_REVIEW = (FinanceTransaction.status == "needs_review", FinanceTransaction.deleted_at.is_(None))
LIVE = (FinanceTransaction.deleted_at.is_(None),)


async def test_trusted_complete_candidate_auto_books_one_expense(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    outcome, effects = await ingest(db, user_id, parsed(), body=BODY)

    assert outcome.status == "auto_posted"
    assert outcome.transaction_id
    assert len(effects) == 1
    assert await _count(db, user_id, FinanceTransaction) == 1
    source = (
        await db.execute(select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == user_id))
    ).scalar_one()
    assert source.source == "gmail"
    assert decrypt_body(source.raw_body_encrypted) == BODY


async def test_candidate_missing_account_identity_stages_an_inline_review_row(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    outcome, _ = await ingest(
        db,
        user_id,
        parsed(amount_minor=25_000, merchant="Swiggy", account_last4=None, account_kind=None),
        external_id="gmail-staged-1",
    )

    assert outcome.status == "staged"
    candidate = await pipeline.get_candidate(db, user_id, outcome.candidate_id)
    assert candidate is not None
    assert candidate.source == "gmail"
    assert candidate.kind == "expense"
    assert candidate.amount_minor == 25_000
    # Staged = one needs_review row in the feed with a question; nothing posted.
    assert await _count(db, user_id, FinanceTransaction, *POSTED) == 0
    assert await _count(db, user_id, FinanceTransaction, *IN_REVIEW) == 1
    assert await _count(db, user_id, FinanceCaptureCandidate) == 1
    row = await finance_service.get_transaction(db, user_id, outcome.transaction_id)
    assert candidate.transaction_id == row.id
    assert row.review_question == "Is ₹250 to Swiggy yours?"
    assert row.review_options == [{"label": "Yes, it's mine", "patch": {}}]
    total, _ = await finance_service.month_spend(db, user_id, SPEND_DAY)
    assert total == 0  # an unanswered row counts nowhere


async def test_untrusted_candidate_stages_even_when_complete(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    outcome, _ = await ingest(db, user_id, parsed(trusted=False))

    assert outcome.status == "staged"
    assert await _count(db, user_id, FinanceTransaction, *POSTED) == 0
    assert await _count(db, user_id, FinanceTransaction, *IN_REVIEW) == 1


async def test_imported_history_keeps_the_gate_and_notes_provenance(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    booked, _ = await ingest(db, user_id, parsed(), imported_history=True)
    staged, _ = await ingest(
        db,
        user_id,
        parsed(account_last4=None, merchant="Swiggy"),
        external_id="gmail-hist-2",
        imported_history=True,
    )

    assert booked.status == "auto_posted"
    assert staged.status == "staged"
    assert staged.note and pipeline.IMPORT_REVIEW_NOTE in staged.note


async def test_unmatched_and_non_material_evidence_never_enters_review(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    unparsed, _ = await ingest(db, user_id, None, external_id="gmail-none")
    otp, _ = await ingest(
        db, user_id, parsed(kind="ignored", amount_minor=None), external_id="gmail-otp"
    )

    assert unparsed.status == "parse_failed"
    assert otp.status == "ignored"
    assert await _count(db, user_id, FinanceSourceRecord) == 2
    assert await _count(db, user_id, FinanceCaptureCandidate) == 0
    assert await _count(db, user_id, FinanceTransaction) == 0


async def test_retried_evidence_is_idempotent(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    first, _ = await ingest(db, user_id, parsed())
    second, _ = await ingest(db, user_id, parsed())

    assert first.status == "auto_posted"
    assert second.duplicate is True
    assert second.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_strong_duplicate_merges_and_never_double_counts(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    await ingest(db, user_id, parsed())
    duplicate, _ = await ingest(db, user_id, parsed(), external_id="gmail-2")

    assert duplicate.status == "merged"
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_medium_duplicate_is_staged_for_a_human(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    await ingest(db, user_id, parsed())
    possible_duplicate, _ = await ingest(
        db, user_id, parsed(merchant="UBER"), external_id="gmail-3"
    )

    assert possible_duplicate.status == "staged"
    candidate = await pipeline.get_candidate(db, user_id, possible_duplicate.candidate_id)
    assert candidate is not None
    assert "duplicate" in (candidate.note or "").lower()
    assert await _count(db, user_id, FinanceTransaction, *POSTED) == 1
    staged = await finance_service.get_transaction(db, user_id, possible_duplicate.transaction_id)
    assert staged.status == "needs_review"
    assert staged.review_question == (
        "Is this ₹6,000 to UBER on 26 Oct a separate payment, not a repeat?"
    )


async def test_review_accept_materialises_and_ignore_never_books(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    staged, _ = await ingest(
        db,
        user_id,
        parsed(amount_minor=25_000, merchant="Swiggy", account_last4=None, account_kind=None),
        external_id="gmail-staged-2",
    )
    candidate, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, head_name="Dining"
    )
    assert candidate.status == "approved"
    assert transaction is not None
    assert transaction.amount_minor == 25_000
    # Accepting posts the staged row itself; it never books a second one.
    assert transaction.id == staged.transaction_id and transaction.status == "posted"
    assert await _count(db, user_id, FinanceTransaction, *LIVE) == 1

    ignored, _ = await ingest(
        db,
        user_id,
        parsed(amount_minor=70_000, merchant="UBER", account_last4=None, account_kind=None),
        external_id="gmail-ignore-1",
    )
    ignored_candidate = await pipeline.ignore_candidate(db, user_id, ignored.candidate_id)
    assert ignored_candidate.status == "ignored"
    # Ignoring takes the staged row out of the feed.
    assert await _count(db, user_id, FinanceTransaction, *LIVE) == 1


async def test_accept_rechecks_and_merges_a_now_strong_duplicate(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    account = await _account(db, user_id, "2210")

    await ingest(db, user_id, parsed())
    staged, _ = await ingest(db, user_id, parsed(merchant="UBER"), external_id="gmail-4")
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
    # The staged duplicate row leaves the feed; the first booking and the
    # owner's row remain.
    assert await _count(db, user_id, FinanceTransaction, *LIVE) == 2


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
    staged, _ = await ingest(
        db,
        user_id,
        parsed(kind="unknown", amount_minor=120_000, merchant="TOIT"),
        external_id="gmail-unknown-1",
    )
    assert staged.status == "staged"

    _, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, direction="income"
    )

    assert transaction is not None
    assert transaction.direction == "income"
    assert await _count(db, user_id, FinanceTransaction) == 2


@pytest.mark.parametrize(
    ("kind", "spend_contribution"),
    [("transfer", 0), ("income", 0), ("refund", -1_840_000)],
)
async def test_non_expense_kinds_book_without_inflating_spending(
    db, sample_user, kind, spend_contribution
):
    """A card-bill transfer and income never count as spending; a refund subtracts."""
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "5678", kind="bank", name="SBI")

    outcome, _ = await ingest(
        db,
        user_id,
        parsed(
            kind=kind,
            amount_minor=1_840_000,
            merchant=None,
            account_last4="5678",
            account_kind="bank",
        ),
    )

    row = (
        await db.execute(select(FinanceTransaction).where(FinanceTransaction.user_id == user_id))
    ).scalar_one()
    assert outcome.status == "auto_posted"
    assert row.direction == kind
    total, _one_off = await finance_service.month_spend(db, user_id, SPEND_DAY)
    assert total == spend_contribution


async def test_same_reference_id_strong_merges_into_one_transaction(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    first, _ = await ingest(db, user_id, parsed(reference_id="UTR-9001"))
    # A different merchant, amount and day would defeat the amount/day matcher;
    # only the shared reference id can identify this as the same payment.
    second, _ = await ingest(
        db,
        user_id,
        parsed(
            reference_id="UTR-9001",
            merchant="OTHER SHOP",
            amount_minor=700_000,
            occurred_on=date(2026, 10, 27),
        ),
        external_id="gmail-2",
    )

    assert first.status == "auto_posted"
    assert second.status == "merged"
    assert second.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1
