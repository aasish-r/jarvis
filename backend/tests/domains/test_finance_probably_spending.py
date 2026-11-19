"""Probably spending (#526): a labelled estimate for waiting rows.

Spent stays proven-only. A waiting (``needs_review``) row counts toward the
estimate only when it is an expense whose staged reasons are all "ordinary
spending we could not confirm" and its text does not read as own money moving.
"""

from datetime import date, datetime

import pytest

from app.core.models import User
from app.domains.finance import probably_spending as probably
from app.domains.finance import service
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord

AS_OF = date(2026, 11, 15)
_COUNTER = [0]


async def _waiting(
    db,
    user_id,
    *,
    reasons: list[str] | None = ("new_account",),
    candidate_status="staged",
    amount=100_000,
    occurred_on=date(2026, 11, 5),
    **row,
):
    data = {
        "occurred_on": occurred_on,
        "amount_minor": amount,
        "my_share_minor": row.pop("my_share_minor", amount),
        "direction": "expense",
        "merchant": "Corner Cafe",
        "status": "needs_review",
    }
    data.update(row)
    created = await service.create_transaction(db, user_id, data)
    if reasons is not None:
        _COUNTER[0] += 1
        record = FinanceSourceRecord(
            user_id=user_id,
            source="gmail",
            external_message_id=f"m-{_COUNTER[0]}",
            sender="alerts@bank.example",
            subject="alert",
            received_at=datetime(2026, 11, 5, 8, 0),
            raw_body_encrypted=b"x",
        )
        db.add(record)
        await db.flush()
        db.add(
            FinanceCaptureCandidate(
                user_id=user_id,
                source="gmail",
                source_record_id=record.id,
                status=candidate_status,
                kind="expense",
                transaction_id=created.id,
                review_reasons=list(reasons),
            )
        )
        await db.flush()
    return created


async def _estimate(db, user_id, **filters):
    return await service.probably_spending(
        db, user_id, date_from=date(2026, 11, 1), date_to=date(2026, 11, 30), **filters
    )


@pytest.mark.parametrize(
    ("reasons", "counts"),
    [
        (["new_account"], True),
        (["no_account", "sender_untrusted"], True),
        (["low_confidence"], False),
        (["type_unclear"], False),
        (["type_conflict"], False),
        (["investment_unpaired"], False),
        (["self_transfer_unpaired"], False),
        (["card_unknown"], False),
        (["possible_duplicate"], False),
        (["no_amount"], False),
        (["amount_unverified"], False),
        (["amount_unanchored"], False),
        (["amount_ambiguous"], False),
        (["failure_language"], False),
        (["new_account", "possible_duplicate"], False),
        (["new_account", "card_unknown"], False),
        ([], False),
        (None, False),
    ],
)
async def test_reasons_decide_whether_a_waiting_row_counts(db, sample_user, reasons, counts):
    await _waiting(db, sample_user.id, reasons=reasons)
    result = await _estimate(db, sample_user.id)
    if counts:
        assert result == {"2026-11": probably.ProbablySpending(minor=100_000, count=1)}
    else:
        assert result == {}


@pytest.mark.parametrize(
    "row",
    [
        {"counterparty": "Transfer to payee Car"},
        {"title": "Card payment to RVAN Ventures"},
        {"tags": ["credit-card"]},
        {"tags": ["loan"]},
        {"direction": "transfer"},
        {"direction": "income", "my_share_minor": 100_000},
    ],
)
async def test_own_money_text_and_other_types_never_count(db, sample_user, row):
    await _waiting(db, sample_user.id, **row)
    assert await _estimate(db, sample_user.id) == {}


async def test_candidate_must_be_staged(db, sample_user):
    await _waiting(db, sample_user.id, candidate_status="approved")
    assert await _estimate(db, sample_user.id) == {}


async def test_posted_and_deleted_rows_are_not_waiting(db, sample_user):
    posted = await _waiting(db, sample_user.id, status="posted")
    gone = await _waiting(db, sample_user.id)
    await service.soft_delete_transaction(db, gone)
    assert posted.status == "posted"
    assert await _estimate(db, sample_user.id) == {}


async def test_amount_is_my_share_and_months_bucket_separately(db, sample_user):
    uid = sample_user.id
    await _waiting(db, uid, amount=600_000, my_share_minor=200_000)
    await _waiting(db, uid, amount=50_000)
    await _waiting(db, uid, amount=70_000, occurred_on=date(2026, 10, 20))
    result = await service.probably_spending(
        db, uid, date_from=date(2026, 10, 1), date_to=date(2026, 11, 30)
    )
    assert result == {
        "2026-10": probably.ProbablySpending(minor=70_000, count=1),
        "2026-11": probably.ProbablySpending(minor=250_000, count=2),
    }


async def test_another_owner_is_ignored(db, sample_user):
    other = User(email="o2@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    await _waiting(db, other.id)
    assert await _estimate(db, sample_user.id) == {}
    assert len(await _estimate(db, other.id)) == 1


async def test_filters_narrow_the_estimate(db, sample_user):
    uid = sample_user.id
    groceries = await service.create_head(db, uid, "Groceries")
    await _waiting(db, uid, head_id=groceries.id, amount=30_000, tags=["trip"])
    await _waiting(db, uid, amount=40_000)
    assert (await _estimate(db, uid, head_id=groceries.id))["2026-11"].minor == 30_000
    assert (await _estimate(db, uid, tag="trip"))["2026-11"].minor == 30_000
    assert (await _estimate(db, uid))["2026-11"].minor == 70_000
    assert await _estimate(db, uid, status="posted") == {}
    assert await _estimate(db, uid, direction="income") == {}
    assert (await _estimate(db, uid, direction="expense"))["2026-11"].count == 2


# --- Responses: Spent never moves ------------------------------------------------


async def test_month_overview_and_trends_carry_the_estimate_and_spent_is_unchanged(
    db, sample_user, monkeypatch
):
    uid = sample_user.id
    await service.create_transaction(
        db,
        uid,
        {
            "occurred_on": date(2026, 11, 3),
            "amount_minor": 90_000,
            "my_share_minor": 90_000,
            "direction": "expense",
            "merchant": "Posted Cafe",
        },
    )
    month_before = await service.month_cash_flow(db, uid, month="2026-11")
    await _waiting(db, uid, amount=42_000)
    await _waiting(db, uid, amount=5_000, reasons=["possible_duplicate"])

    month = await service.month_cash_flow(db, uid, month="2026-11")
    assert month.spent_minor == month_before.spent_minor == 90_000
    assert (month.probably_spending_minor, month.probably_spending_count) == (42_000, 1)
    assert month.needs_review_minor == 47_000

    overview = await service.get_overview(db, uid, as_of=AS_OF)
    assert overview.month.total_minor == 90_000
    assert (overview.month.probably_spending_minor, overview.month.probably_spending_count) == (
        42_000,
        1,
    )

    trends = await service.trends(db, uid, months=2, as_of=AS_OF)
    assert [m.total_minor for m in trends.total] == [0, 90_000]
    assert [m.probably_spending_minor for m in trends.total] == [0, 42_000]
    assert [m.probably_spending_count for m in trends.total] == [0, 1]
    assert trends.current_month_total_minor == 90_000
    assert trends.current_month_probably_spending_minor == 42_000
    assert trends.current_month_probably_spending_count == 1

    quiet = await service.month_cash_flow(db, uid, month="2026-10")
    assert (quiet.probably_spending_minor, quiet.probably_spending_count) == (0, 0)


# --- Assistant surface ----------------------------------------------------------


async def _summary(db, user_id):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.ai.capabilities.finance import SummaryInput

    context = CapabilityContext(db=db, user_id=user_id, today=AS_OF)
    capability = build_default_registry().get("finance.summary")
    return (await capability.run(context, SummaryInput(as_of=AS_OF))).output


async def test_summary_quotes_the_estimate_as_probably_and_leaves_spent_alone(db, sample_user):
    uid = sample_user.id
    await service.create_transaction(
        db,
        uid,
        {
            "occurred_on": date(2026, 11, 3),
            "amount_minor": 90_000,
            "my_share_minor": 90_000,
            "direction": "expense",
            "merchant": "Posted Cafe",
        },
    )
    before = await _summary(db, uid)
    assert before["probably_spending_label"] is None

    await _waiting(db, uid, amount=3_000_000)
    await _waiting(db, uid, amount=1_200_000)
    await _waiting(db, uid, amount=5_000_000, reasons=["card_unknown"])
    after = await _summary(db, uid)

    assert after["month_spend_label"] == before["month_spend_label"]
    label = after["probably_spending_label"]
    assert "probably" in label and "₹42,000" in label
    assert "2 waiting payments" in label and "not in Spent" in label


async def test_usual_price_reports_the_waiting_rows_it_left_out(db, sample_user):
    from app.domains.finance import money_values

    uid = sample_user.id
    head = await service.create_head(db, uid, "Shopping")
    for index, share in enumerate([100_000, 300_000]):
        await service.create_transaction(
            db,
            uid,
            {
                "amount_minor": share,
                "occurred_on": date(2026, 10, 1 + index),
                "head_id": head.id,
                "merchant": "Fabindia",
            },
        )
    for _ in range(2):
        await _waiting(db, uid, head_id=head.id, amount=9_000_000)
    await _waiting(db, uid, amount=9_000_000)  # a different Head: not in scope

    advice = await money_values.advice_context(db, uid, heads=[(head.id, "Shopping")])
    (price,) = advice.usual_prices
    assert (price.median_minor, price.count, price.skipped_waiting) == (200_000, 2, 2)
