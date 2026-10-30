"""Evidence-first pipeline: auto-book, stage, dedupe, review, no double counting (#330).

The pipeline is exercised against the in-memory DB with the pinned email
fixtures. These tests pin: trusted complete parses post once, re-sync is
idempotent, ambiguous parses stage with evidence and no ledger row, strong
duplicates merge, medium duplicates wait for a human, and transfers/refunds/
income never count as spending.
"""

from dataclasses import replace
from datetime import date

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
from tests.domains import finance_capture_fixtures as fixtures

SPEND_DAY = date(2026, 10, 26)


async def _account(db, user_id, last4: str, *, kind="credit_card", name="Infinia"):
    return await finance_service.create_account(
        db,
        user_id,
        {"name": name, "kind": kind, "last4": last4, "balance_minor": 0},
    )


async def _seed_heads(db, user_id) -> None:
    # The pipeline suggests a Head only among the owner's existing Heads.
    await finance_service.list_heads(db, user_id)


async def _count(db, user_id, model, *clauses) -> int:
    statement = select(func.count()).select_from(model).where(model.user_id == user_id, *clauses)
    return int((await db.execute(statement)).scalar_one())


async def _ingest(db, user_id, email):
    begin_effects()
    outcome = await pipeline.ingest_email(db, user_id, email)
    return outcome, drain_effects()


async def test_trusted_complete_parse_auto_books_one_expense(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    account = await _account(db, user_id, "2210")

    outcome, effects = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)

    assert outcome.status == "auto_posted"
    assert outcome.transaction_id
    assert "finance" in effects
    transaction = await finance_service.get_transaction(db, user_id, outcome.transaction_id)
    assert transaction is not None
    assert transaction.amount_minor == 600_000
    assert transaction.my_share_minor == 600_000
    assert transaction.direction == "expense"
    assert transaction.source == "gmail"
    assert transaction.external_ref == "gmail-hdfc-spend-1"
    assert transaction.occurred_on == SPEND_DAY
    assert transaction.account_id == account.id
    heads = {head.id: head.name for head in await finance_service.list_heads(db, user_id)}
    assert heads[transaction.head_id] == "Car service"

    candidate = await pipeline.get_candidate(db, user_id, outcome.candidate_id)
    assert candidate is not None
    assert candidate.status == "auto_posted"
    assert candidate.transaction_id == transaction.id


async def test_evidence_is_encrypted_and_parser_versioned(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    outcome, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)

    source = await db.get(FinanceSourceRecord, outcome.source_record_id)
    assert source is not None
    assert source.parser_version == "1"
    assert source.raw_body_encrypted is not None
    assert b"Rs 6,000" not in source.raw_body_encrypted
    assert decrypt_body(source.raw_body_encrypted) == fixtures.HDFC_CARD_SPEND.body_text
    assert source.sender is not None and "hdfcbank.net" in source.sender


async def test_reingesting_the_same_message_is_idempotent(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    first, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)
    second, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)

    assert second.source_record_id == first.source_record_id
    assert second.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1
    assert await _count(db, user_id, FinanceSourceRecord) == 1
    assert await _count(db, user_id, FinanceCaptureCandidate) == 1


async def test_ambiguous_parse_stages_evidence_and_no_ledger_row(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)

    outcome, effects = await _ingest(db, user_id, fixtures.AMBIGUOUS_NO_IDENTITY)

    assert outcome.status == "staged"
    assert "finance" in effects
    assert await _count(db, user_id, FinanceTransaction) == 0
    candidate = await pipeline.get_candidate(db, user_id, outcome.candidate_id)
    assert candidate is not None
    assert candidate.status == "staged"
    assert candidate.amount_minor == 90_000
    assert candidate.merchant == "TOIT"
    assert candidate.occurred_on == SPEND_DAY
    heads = {head.id: head.name for head in await finance_service.list_heads(db, user_id)}
    assert heads[candidate.suggested_head_id] == "Dining"

    staged = await pipeline.list_staged_candidates(db, user_id)
    assert [(row.id, source.subject) for row, source in staged] == [
        (candidate.id, fixtures.AMBIGUOUS_NO_IDENTITY.subject)
    ]


async def test_review_accept_materialises_through_the_finance_service(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    outcome, _ = await _ingest(db, user_id, fixtures.AMBIGUOUS_NO_IDENTITY)

    candidate, transaction = await pipeline.accept_candidate(
        db, user_id, outcome.candidate_id, head_name="Dining"
    )

    assert transaction is not None
    assert candidate.status == "approved"
    assert candidate.transaction_id == transaction.id
    assert candidate.reviewed_at is not None
    assert transaction.amount_minor == 90_000
    assert transaction.external_ref == fixtures.AMBIGUOUS_NO_IDENTITY.message_id
    heads = {head.id: head.name for head in await finance_service.list_heads(db, user_id)}
    assert heads[transaction.head_id] == "Dining"
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_review_ignore_never_creates_an_expense(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    outcome, _ = await _ingest(db, user_id, fixtures.AMBIGUOUS_NO_IDENTITY)

    candidate = await pipeline.ignore_candidate(db, user_id, outcome.candidate_id)

    assert candidate.status == "ignored"
    assert candidate.ignored_at is not None
    assert await _count(db, user_id, FinanceTransaction) == 0
    assert await pipeline.list_staged_candidates(db, user_id) == []


async def test_strong_duplicate_merges_and_never_double_counts(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    first, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)
    duplicate, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND_DUPLICATE)

    assert first.status == "auto_posted"
    assert duplicate.status == "merged"
    assert duplicate.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1
    merged = await pipeline.get_candidate(db, user_id, duplicate.candidate_id)
    assert merged is not None and merged.status == "merged"


async def test_medium_duplicate_is_staged_for_a_human(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)
    possible_duplicate, _ = await _ingest(
        db, user_id, fixtures.HDFC_CARD_SAME_AMOUNT_OTHER_MERCHANT
    )

    assert possible_duplicate.status == "staged"
    assert await _count(db, user_id, FinanceTransaction) == 1
    candidate = await pipeline.get_candidate(db, user_id, possible_duplicate.candidate_id)
    assert candidate is not None
    assert "duplicate" in (candidate.note or "").lower()


async def test_reference_id_wins_over_a_different_merchant(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "5678", kind="bank", name="SBI")

    first, _ = await _ingest(db, user_id, fixtures.SBI_UPI_DEBIT)
    variant = replace(
        fixtures.SBI_UPI_DEBIT_SAME_REF,
        message_id="gmail-sbi-upi-1-other-merchant",
        body_text=(
            "Your A/c XX5678 has been debited by Rs.1,299.00 on 26-10-26 to VPA "
            "zomato@ybl (UPI Ref No 412345678901)."
        ),
    )
    second, _ = await _ingest(db, user_id, variant)

    assert first.status == "auto_posted"
    assert second.status == "merged"
    assert second.transaction_id == first.transaction_id
    assert await _count(db, user_id, FinanceTransaction) == 1


async def test_otp_is_evidence_only_with_no_candidate(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")

    outcome, _ = await _ingest(db, user_id, fixtures.OTP_ALERT)

    assert outcome.status == "ignored"
    assert outcome.candidate_id is None
    assert await _count(db, user_id, FinanceCaptureCandidate) == 0
    assert await _count(db, user_id, FinanceTransaction) == 0
    source = await db.get(FinanceSourceRecord, outcome.source_record_id)
    assert source is not None and "OTP" in (source.parse_note or "")


async def test_unmatched_sender_is_kept_as_evidence_only(db, sample_user):
    user_id = sample_user.id
    outcome, _ = await _ingest(db, user_id, fixtures.UNKNOWN_SENDER)
    assert outcome.status == "parse_failed"
    assert await _count(db, user_id, FinanceCaptureCandidate) == 0
    assert await _count(db, user_id, FinanceSourceRecord) == 1


async def test_transfer_income_and_refund_never_count_as_spending(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "4321", kind="credit_card", name="Axis")
    await _account(db, user_id, "9999", kind="bank", name="Kotak")
    await _account(db, user_id, "2210", kind="credit_card", name="Infinia")

    transfer, _ = await _ingest(db, user_id, fixtures.AXIS_CARD_PAYMENT)
    income, _ = await _ingest(db, user_id, fixtures.KOTAK_SALARY_CREDIT)
    refund, _ = await _ingest(db, user_id, fixtures.HDFC_REFUND)

    assert transfer.status == "auto_posted"
    assert income.status == "auto_posted"
    assert refund.status == "auto_posted"
    total, one_off = await finance_service.month_spend(db, user_id, date(2026, 10, 29))
    assert total == -120_000  # only the refund contributes; never income/transfer
    assert one_off == 0


# --- Review remediation: accept-time dedupe and direction override -----------


async def test_accept_rechecks_and_merges_a_now_strong_duplicate(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    account = await _account(db, user_id, "2210")

    await _ingest(db, user_id, fixtures.HDFC_CARD_SPEND)
    staged, _ = await _ingest(db, user_id, fixtures.HDFC_CARD_SAME_AMOUNT_OTHER_MERCHANT)
    assert staged.status == "staged"

    # Another capture now books the same UBER payment before the human accepts.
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
    assert await _count(db, user_id, FinanceTransaction) == 2

    candidate, transaction = await pipeline.accept_candidate(db, user_id, staged.candidate_id)

    assert candidate.status == "merged"
    assert transaction is not None and transaction.id == existing.id
    assert await _count(db, user_id, FinanceTransaction) == 2


async def test_accept_unknown_candidate_with_an_explicit_direction(db, sample_user):
    user_id = sample_user.id
    await _seed_heads(db, user_id)
    await _account(db, user_id, "2210")
    unknown_email = replace(
        fixtures.HDFC_CARD_SPEND,
        message_id="gmail-hdfc-unknown-1",
        body_text=("Rs 1,200.00 credited to your HDFC Bank credit card ending 2210 on 26-10-26."),
    )

    staged, _ = await _ingest(db, user_id, unknown_email)
    assert staged.status == "staged"
    candidate = await pipeline.get_candidate(db, user_id, staged.candidate_id)
    assert candidate is not None and candidate.kind == "unknown"

    _, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, direction="income"
    )

    assert transaction is not None
    assert transaction.direction == "income"
    assert transaction.my_share_minor == 120_000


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
    unknown_email = replace(
        fixtures.HDFC_CARD_SPEND,
        message_id="gmail-hdfc-unknown-direction-1",
        body_text=(
            "Rs 1,200.00 credited to your HDFC Bank credit card ending 2210 at TOIT on 26-10-26."
        ),
    )
    staged, _ = await _ingest(db, user_id, unknown_email)
    assert staged.status == "staged"

    _, transaction = await pipeline.accept_candidate(
        db, user_id, staged.candidate_id, direction="income"
    )

    # If matching ran with the candidate's (unknown→expense) direction it would
    # have merged into the same-amount/day TOIT expense and this income side
    # would never be booked.
    assert transaction is not None
    assert transaction.direction == "income"
    assert await _count(db, user_id, FinanceTransaction) == 2
