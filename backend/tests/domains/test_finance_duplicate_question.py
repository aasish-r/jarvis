"""The possible-duplicate question lays both expenses side by side (#545).

Behaviour at the capture boundary: ingest a repeat, re-check it, answer it.
No test touches the network or a model.
"""

from datetime import date

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline, requeue
from app.domains.finance.capture.pipeline import QUESTION_LIMIT, ExpenseFacts
from tests.domains.finance_capture_fixtures import ingest, parsed

DAY = date(2026, 11, 12)


async def _setup(db, user_id) -> None:
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "Infinia", "kind": "credit_card", "last4": "2210", "balance_minor": 0}
    )


async def _repeat(db, user_id, *, first_note=None, second_note=None, reference=None):
    """A posted Swiggy expense, then the same amount from another message (staged)."""
    await ingest(
        db,
        user_id,
        parsed(
            amount_minor=45_000,
            merchant="Swiggy",
            occurred_on=DAY,
            reference_id=reference,
            note=first_note,
        ),
    )
    outcome, _ = await ingest(
        db,
        user_id,
        parsed(amount_minor=45_000, merchant="Zomato", occurred_on=DAY, note=second_note),
        external_id="gmail-2",
    )
    assert outcome.status == "staged"
    return await finance_service.get_transaction(db, user_id, outcome.transaction_id)


def _lines(question: str) -> dict[str, str]:
    head, *rest = question.splitlines()
    out = {"question": head}
    for line in rest:
        label, _, text = line.partition(": ")
        out[label] = text
    return out


async def test_s1_a_staged_repeat_shows_this_one_and_the_earlier_expense(db, sample_user):
    await _setup(db, sample_user.id)
    row = await _repeat(db, sample_user.id, reference="REF-1", second_note="lunch")

    lines = _lines(row.review_question)
    assert lines["question"].endswith("again on 12 Nov — a separate payment?")
    this, earlier = lines["This one"], lines["Earlier"]
    assert this.startswith("₹450 · Zomato · 12 Nov · Infinia ••2210 · Gmail")
    assert earlier.startswith("₹450 · Swiggy · 12 Nov · Infinia ••2210 · Gmail")
    assert "Ref REF-1" in earlier
    assert "lunch" in this


async def test_s2_a_re_asked_row_carries_the_same_two_lines(db, sample_user):
    await _setup(db, sample_user.id)
    row = await _repeat(db, sample_user.id)
    fresh = row.review_question
    row.review_question = "stale"
    await db.flush()

    await requeue.requeue_existing(db, sample_user.id)

    assert row.review_question != "stale"
    lines = _lines(row.review_question)
    assert "This one" in lines and "Earlier" in lines
    assert lines["Earlier"].startswith("₹450 · Swiggy · 12 Nov")
    assert lines["question"] == _lines(fresh)["question"]


async def test_s3_unknown_fields_are_left_out(db, sample_user):
    await _setup(db, sample_user.id)
    row = await _repeat(db, sample_user.id)

    lines = _lines(row.review_question)
    for line in (lines["This one"], lines["Earlier"]):
        assert "None" not in line
        assert " ·  · " not in line and not line.endswith(" ·")
        assert "Ref" not in line  # neither expense has a reference


async def test_s3_a_row_with_no_account_or_date_just_drops_them(db, sample_user):
    await _setup(db, sample_user.id)
    earlier = await _repeat(db, sample_user.id)
    text = await pipeline.duplicate_question(
        db,
        sample_user.id,
        "Q?",
        this=ExpenseFacts(amount_minor=100, payee=None, day=None),
        earlier=earlier.id,
    )
    assert text.splitlines()[1] == "This one: ₹1"
    assert "None" not in text


async def test_s4_a_long_note_is_shortened_first_and_the_core_stays(db, sample_user):
    await _setup(db, sample_user.id)
    long_note = "very long note " * 60
    row = await _repeat(db, sample_user.id, first_note=long_note, second_note=long_note)

    assert len(row.review_question) <= QUESTION_LIMIT
    lines = _lines(row.review_question)
    for line in (lines["This one"], lines["Earlier"]):
        assert line.startswith("₹450 · ")
        assert "12 Nov" in line and "Infinia ••2210" in line


async def test_s5_both_answers_behave_as_before(db, sample_user):
    await _setup(db, sample_user.id)
    row = await _repeat(db, sample_user.id)
    assert row.review_options == [
        {"label": "Yes, separate", "patch": {}},
        {"label": "No, same one", "patch": {"duplicate_answer": "same"}},
    ]
    await finance_service.update_transaction(
        db, sample_user.id, row, {"duplicate_answer": "same", "status": "posted"}
    )
    assert row.deleted_at is not None

    outcome, _ = await ingest(
        db,
        sample_user.id,
        parsed(amount_minor=45_000, merchant="Zomato", occurred_on=DAY),
        external_id="gmail-3",
    )
    other = await finance_service.get_transaction(db, sample_user.id, outcome.transaction_id)
    await finance_service.update_transaction(db, sample_user.id, other, {"status": "posted"})
    assert other.status == "posted" and other.deleted_at is None


async def test_s2_a_repeat_that_waited_on_the_account_asks_with_both_expenses(db, sample_user):
    await _setup(db, sample_user.id)
    row = await _repeat(db, sample_user.id)
    account = (await finance_service.list_accounts(db, sample_user.id))[0]
    candidate = await finance_service._staged_candidate_of(db, sample_user.id, row.id)
    candidate.review_reasons = ["no_account", "possible_duplicate"]
    row.review_question = "Which account paid ₹450 to Zomato?"
    await db.flush()

    await finance_service.update_transaction(
        db, sample_user.id, row, {"account_id": account.id, "status": "posted"}
    )

    assert row.status == "needs_review"
    lines = _lines(row.review_question)
    assert lines["question"].endswith("a separate payment?")
    assert "Zomato" in lines["This one"] and "Swiggy" in lines["Earlier"]
