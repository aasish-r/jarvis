"""What the capture pipeline asks, and does not ask, about a payment.

Shop QR handles are merchants (not people), two different payment references are
two payments (not a repeat), and an answered row is no longer a waiting question.
"""

from datetime import date

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from tests.domains.finance_capture_fixtures import ingest, parsed

DAY = date(2026, 10, 26)


def _ask(payee: str, direction: str = "expense") -> str:
    question, _options = pipeline.review_prompt(
        "type_unclear", amount_minor=5_000, payee=payee, direction=direction, day=DAY
    )
    return question


@pytest.mark.parametrize(
    "handle",
    [
        "paytmqr2810050501011abcd@paytm",
        "paytm.s1xy2z3@pty",
        "BharatPe09876543210@yesbankltd",
        "Q123456789@ybl",
        "MAB.0371234567@axl",
        "gpay-11234567890@okbizaxis",
        "freshmart@okbizicici",
        "Hill Top FILLING STATION",
    ],
)
def test_shop_qr_handles_get_the_plain_spending_question(handle):
    question = _ask(handle)
    assert "family" not in question
    assert question.endswith("— spending or money moved?")


@pytest.mark.parametrize("handle", ["asha.rao@okhdfcbank", "9876543210@ybl", "Ravi Kumar"])
def test_personal_payees_still_offer_family(handle):
    assert "family" in _ask(handle)


async def _seed(db, user_id):
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "Card", "kind": "credit_card", "last4": "2210", "balance_minor": 0}
    )


async def test_different_payment_references_are_not_a_repeat(db, sample_user):
    user_id = sample_user.id
    await _seed(db, user_id)
    await ingest(db, user_id, parsed(reference_id="412345678901"))

    second, _ = await ingest(
        db,
        user_id,
        parsed(merchant="UBER", reference_id="412345678999"),
        external_id="gmail-2",
    )

    assert second.status == "auto_posted"


@pytest.mark.parametrize("first_ref,second_ref", [(None, "412345678999"), ("412345678901", None)])
async def test_a_side_without_a_reference_still_asks_about_a_repeat(
    db, sample_user, first_ref, second_ref
):
    user_id = sample_user.id
    await _seed(db, user_id)
    await ingest(db, user_id, parsed(reference_id=first_ref))

    second, _ = await ingest(
        db, user_id, parsed(merchant="UBER", reference_id=second_ref), external_id="gmail-2"
    )

    assert second.status == "staged"
    row = await finance_service.get_transaction(db, user_id, second.transaction_id)
    assert "again" in row.review_question


async def test_answered_rows_leave_the_staged_listing(db, sample_user):
    user_id = sample_user.id
    await finance_service.list_heads(db, user_id)
    waiting, _ = await ingest(
        db, user_id, parsed(account_last4=None, account_kind=None), external_id="gmail-a"
    )
    answered, _ = await ingest(
        db,
        user_id,
        parsed(account_last4=None, account_kind=None, amount_minor=700_000),
        external_id="gmail-b",
    )
    removed, _ = await ingest(
        db,
        user_id,
        parsed(account_last4=None, account_kind=None, amount_minor=800_000),
        external_id="gmail-c",
    )
    assert {c.id for c, _ in await pipeline.list_staged_candidates(db, user_id)} == {
        waiting.candidate_id,
        answered.candidate_id,
        removed.candidate_id,
    }

    row = await finance_service.get_transaction(db, user_id, answered.transaction_id)
    await finance_service.update_transaction(db, user_id, row, {"status": "posted"})
    gone = await finance_service.get_transaction(db, user_id, removed.transaction_id)
    await finance_service.soft_delete_transaction(db, gone)
    await db.flush()

    listed = {c.id for c, _ in await pipeline.list_staged_candidates(db, user_id)}
    assert listed == {waiting.candidate_id}


async def test_posting_a_row_closes_its_candidate_and_an_undo_reopens_it(db, sample_user):
    user_id = sample_user.id
    await finance_service.list_heads(db, user_id)
    answered, _ = await ingest(
        db, user_id, parsed(account_last4=None, account_kind=None), external_id="gmail-a"
    )
    automated, _ = await ingest(
        db,
        user_id,
        parsed(account_last4=None, account_kind=None, amount_minor=700_000),
        external_id="gmail-b",
    )
    assert answered.status == automated.status == pipeline.STAGED

    row = await finance_service.get_transaction(db, user_id, answered.transaction_id)
    await finance_service.update_transaction(db, user_id, row, {"status": "posted"})
    other = await finance_service.get_transaction(db, user_id, automated.transaction_id)
    await finance_service.update_transaction(
        db, user_id, other, {"status": "posted"}, owner_edit=False
    )
    await db.flush()

    owner_answer = await pipeline.get_candidate(db, user_id, answered.candidate_id)
    automated_post = await pipeline.get_candidate(db, user_id, automated.candidate_id)
    assert owner_answer.status == pipeline.CHOSEN and owner_answer.reviewed_at is not None
    assert automated_post.status == pipeline.AUTO_POSTED

    # An undo puts the row back to waiting: its question is a review item again.
    await finance_service.update_transaction(
        db, user_id, row, {"status": "needs_review"}, owner_edit=False
    )
    await db.flush()
    reopened = await pipeline.get_candidate(db, user_id, answered.candidate_id)
    assert reopened.status == pipeline.STAGED and reopened.reviewed_at is None
    listed = {c.id for c, _ in await pipeline.list_staged_candidates(db, user_id)}
    assert listed == {answered.candidate_id}
