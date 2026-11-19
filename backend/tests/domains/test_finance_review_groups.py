"""One Money question per payee: a payee group in the review queue.

Rows from one payee that ask what the payee *is* (a type question whose every
answer only reclassifies the row) are one question with a count; the bell says
"…and N more for this payee", the queue counts the group once, and answering it
(the Pane's tap or the Assistant) covers the group through ``for_payee`` unless
the owner says it is just this one. Questions about one payment, rows the owner
edited and the other side of the money flow never group.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import finance_review_view
from app.domains.finance import review_queue, service
from app.domains.suggestions.finance_review import FINANCE_REVIEW
from app.domains.suggestions.models import Suggestion

DAY = date(2026, 11, 12)
PERSON = "V KAMESWARA RAO"


async def _person_row(db, user_id, *, amount, day=DAY, payee=PERSON, direction="expense"):
    """A row asking "₹X to/from <person> — spending, family or money moved?"."""
    side = "credit" if direction == "income" else "debit"
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": day,
            "direction": direction,
            "counterparty": payee,
            "merchant": payee,
            "source": "gmail",
            "status": "needs_review",
            "review_question": f"₹{amount // 100} {payee} — spending, family or money moved?",
            "review_options": service.person_payee_review_options(side, current=direction),
        },
    )


async def _one_payment_row(db, user_id, *, amount, payee=PERSON):
    """A row asking about this one payment (a possible duplicate)."""
    return await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": amount,
            "occurred_on": DAY,
            "counterparty": payee,
            "merchant": payee,
            "source": "gmail",
            "status": "needs_review",
            "review_question": f"₹{amount // 100} to {payee} again — a separate payment?",
            "review_options": [
                {"label": "Yes, separate", "patch": {}},
                {"label": "No, same one", "patch": {"duplicate_answer": "same"}},
            ],
        },
    )


async def _run(db, user, name, params):
    capability = build_default_registry().get(name)
    assert capability is not None
    context = CapabilityContext(db=db, user_id=user.id, today=DAY)
    return await capability.run(context, capability.input_schema.model_validate(params))


async def _pending_items(db, user_id) -> list[Suggestion]:
    await db.commit()  # the bell is reconciled just before a commit
    rows = (
        (
            await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id,
                    Suggestion.type == FINANCE_REVIEW,
                    Suggestion.status == "pending",
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        await db.refresh(row)
    return list(rows)


async def test_a_payees_type_questions_are_one_question_with_a_count(db, sample_user):
    oldest = await _person_row(db, sample_user.id, amount=100000, day=DAY - timedelta(days=2))
    middle = await _person_row(db, sample_user.id, amount=200000, day=DAY - timedelta(days=1))
    newest = await _person_row(db, sample_user.id, amount=300000)
    await db.commit()

    (question,) = await review_queue.open_questions(db, sample_user.id)

    assert (question.kind, question.ref_id, question.transaction_id) == (
        "row",
        oldest.id,
        newest.id,
    )
    assert question.waiting_count == 3
    assert question.member_ids == (newest.id, middle.id, oldest.id)
    for row in (oldest, middle, newest):
        found = await review_queue.question_for_transaction(db, sample_user.id, row.id)
        assert found is not None and found.key == question.key


async def test_questions_about_one_payment_edited_rows_and_the_other_side_stay_apart(
    db, sample_user
):
    first = await _person_row(db, sample_user.id, amount=100000)
    second = await _person_row(db, sample_user.id, amount=200000)
    duplicate = await _one_payment_row(db, sample_user.id, amount=300000)
    incoming = await _person_row(db, sample_user.id, amount=400000, direction="income")
    edited = await _person_row(db, sample_user.id, amount=500000)
    other = await _person_row(db, sample_user.id, amount=600000, payee="S LAKSHMI DEVI")
    await service.update_transaction(db, sample_user.id, edited, {"title": "Mine to sort"})
    await db.commit()

    questions = await review_queue.open_questions(db, sample_user.id)

    groups = sorted(sorted(question.member_ids) for question in questions)
    assert groups == sorted(
        [
            sorted([first.id, second.id]),
            [duplicate.id],
            [incoming.id],
            [edited.id],
            [other.id],
        ]
    )


async def test_the_bell_says_how_many_more_and_counts_the_group_once(db, sample_user):
    for offset in range(24):
        await _person_row(db, sample_user.id, amount=100000 + offset * 100)
    await _person_row(db, sample_user.id, amount=500000, payee="S LAKSHMI DEVI")

    items = await _pending_items(db, sample_user.id)

    assert len(items) == 2
    by_count = {item.parsed_data["waiting_count"]: item for item in items}
    assert by_count[24].body_text.endswith("…and 23 more for this payee.")
    assert "more for this payee" not in by_count[1].body_text
    assert {item.parsed_data["queue_remaining"] for item in items} == {0}


async def test_a_tap_on_a_group_answers_every_row_and_teaches_the_rule(db, sample_user):
    rows = [await _person_row(db, sample_user.id, amount=100000 + n * 100) for n in range(3)]
    await db.commit()
    shown = (await review_queue.open_questions(db, sample_user.id))[0].transaction_id
    view = (await finance_review_view(db, sample_user.id, shown)).params
    assert (view["payee_waiting_count"], view["waiting_count"], view["open_count"]) == (2, 3, 1)

    result = await _run(
        db, sample_user, "finance.answer_review", {"expense_id": shown, "answer": "Spending"}
    )

    for row in rows:
        await db.refresh(row)
        assert (row.status, row.direction) == ("posted", "expense")
    assert not any(row.user_edited for row in rows if row.id != shown)
    assert "2 more from them resolved" in result.output["summary"]
    assert await service.find_payee_rule(db, sample_user.id, PERSON) is not None
    assert await review_queue.open_questions(db, sample_user.id) == []
    assert await _pending_items(db, sample_user.id) == []


async def test_for_payee_false_answers_just_this_one(db, sample_user):
    rows = [await _person_row(db, sample_user.id, amount=100000 + n * 100) for n in range(3)]
    await db.commit()

    await _run(
        db,
        sample_user,
        "finance.answer_review",
        {"expense_id": rows[0].id, "answer": "Spending", "for_payee": False},
    )

    (question,) = await review_queue.open_questions(db, sample_user.id)
    assert question.waiting_count == 2 and rows[0].id not in question.member_ids
    assert await service.find_payee_rule(db, sample_user.id, PERSON) is None


async def test_an_assistant_answer_on_a_group_covers_it_unless_it_does_not_post(db, sample_user):
    await service.ensure_default_heads(db, sample_user.id)
    rows = [await _person_row(db, sample_user.id, amount=100000 + n * 100) for n in range(3)]
    await db.commit()

    # An edit that does not post the row answers nothing, so nothing rides along;
    # the owner's edit also takes that row out of the group (a rule never claims it).
    await _run(db, sample_user, "finance.update_expense", {"expense_id": rows[0].id, "title": "x"})
    for row in rows:
        await db.refresh(row)
    assert [row.status for row in rows] == ["needs_review"] * 3

    result = await _run(
        db,
        sample_user,
        "finance.update_expense",
        {"expense_id": rows[1].id, "head": "Dining", "status": "posted"},
    )

    for row in rows:
        await db.refresh(row)
    assert [row.status for row in rows] == ["needs_review", "posted", "posted"]
    assert rows[2].head_id == rows[1].head_id is not None
    assert result.undo.params["rule_undo"]


async def test_a_one_payment_question_never_rides_along(db, sample_user):
    answered = await _person_row(db, sample_user.id, amount=100000)
    await _person_row(db, sample_user.id, amount=200000)
    duplicate = await _one_payment_row(db, sample_user.id, amount=300000)
    await db.commit()

    await _run(
        db, sample_user, "finance.answer_review", {"expense_id": answered.id, "answer": "Spending"}
    )

    await db.refresh(duplicate)
    assert duplicate.status == "needs_review"
