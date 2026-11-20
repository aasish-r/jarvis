"""Payee history settles small doubts the way an owner rule would.

Capture -> resulting row: a payee the owner already booked many times the same
way is not asked about again; a split or thin history still asks.
"""

from datetime import date, datetime

from app.domains.finance import service as finance_service
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _head_name, _rows, _run

PAYEE = "zorbo@okbank"


def _alert_email(n: int, *, confidence=0.5, last4="4321", credit=False, **llm) -> corpus.Email:
    body_last4 = f"from account {last4} " if last4 else ""
    return corpus.Email(
        id=f"hist-{n}",
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=f"UPI alert number {n}",
        dkim="hdfcbank.bank.in",
        received=datetime(2026, 11, 12, 14, 5),
        body=(
            f"Dear Customer, Rs.{450 + n}.00 has been "
            + (
                f"credited to your account {last4} by VPA "
                if credit
                else f"debited {body_last4}to VPA "
            )
            + f"{PAYEE} ZORBO TRADERS on 12-11-26. Your UPI transaction reference "
            f"number is 63161234{5000 + n}. Warm Regards, HDFC Bank"
        ),
        llm=corpus._alert(  # noqa: SLF001
            **{
                "kind": "upi_alert",
                "direction": "credit" if credit else "debit",
                "amount": f"Rs.{450 + n}.00",
                "account_last4": last4,
                "institution": "HDFC Bank",
                "counterparty": f"{PAYEE} ZORBO TRADERS",
                "merchant": "Zorbo",
                "occurred_on": "2026-11-12",
                "reference_id": f"63161234{5000 + n}",
                "title": "Zorbo",
                "head": "Shopping",
                "confidence": confidence,
                **llm,
            }
        ),
    )


async def _history(db, user_id, *, directions, head="Groceries", account_id=None):
    heads = {h.name: h.id for h in await finance_service.list_heads(db, user_id)}
    for i, direction in enumerate(directions):
        await finance_service.create_transaction(
            db,
            user_id,
            {
                "occurred_on": date(2026, 10, 1 + i),
                "amount_minor": 10_000 + i,
                "direction": direction,
                "head_id": heads[head] if direction == "expense" else None,
                "account_id": account_id,
                "counterparty": f"{PAYEE} ZORBO TRADERS",
                "merchant": "Zorbo",
            },
        )
    await db.commit()
    return heads


async def _captured(db, user_id, email_id):
    rows = [r for r in await _rows(db, user_id) if r.source == "gmail"]
    assert len(rows) == 1, email_id
    return rows[0]


async def test_history_resolves_low_confidence(db, sample_user):
    await _history(db, sample_user.id, directions=["expense"] * 4)
    email = _alert_email(1)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.direction == "expense"
    assert await _head_name(db, sample_user.id, row.head_id) == "Groceries"


async def test_split_history_still_asks(db, sample_user):
    await _history(db, sample_user.id, directions=["income", "income", "expense", "expense"])
    email = _alert_email(2, credit=True)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"


async def test_thin_history_still_asks(db, sample_user):
    await _history(db, sample_user.id, directions=["income", "income"])
    email = _alert_email(3, credit=True)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"


async def test_one_stray_row_in_five_still_resolves(db, sample_user):
    await _history(db, sample_user.id, directions=["expense"] * 4 + ["income"])
    email = _alert_email(4)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.direction == "expense"


async def test_history_does_not_contradict_the_alerts_own_side(db, sample_user):
    # The history says income, but the alert is a debit: type conflict, still asks.
    await _history(db, sample_user.id, directions=["income"] * 4)
    email = _alert_email(5, transaction_type="income")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"


async def test_owner_rule_beats_history(db, sample_user):
    heads = await _history(db, sample_user.id, directions=["expense"] * 4)
    await finance_service.create_payee_rule(
        db,
        sample_user.id,
        {"match_key": "Zorbo", "head_id": heads["Shopping"], "direction": "expense"},
    )
    await db.commit()
    email = _alert_email(6)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted"
    assert await _head_name(db, sample_user.id, row.head_id) == "Shopping"


async def _two_banks(db, user_id):
    mine = await finance_service.create_account(
        db,
        user_id,
        {"name": "Main", "kind": "bank", "institution": "HDFC Bank", "last4": "4321"},
    )
    other = await finance_service.create_account(
        db,
        user_id,
        {"name": "Spare", "kind": "bank", "institution": "HDFC Bank", "last4": "8765"},
    )
    await db.commit()
    return mine, other


async def test_account_is_inferred_from_dominant_history(db, sample_user):
    mine, _ = await _two_banks(db, sample_user.id)
    await _history(db, sample_user.id, directions=["expense"] * 4, account_id=mine.id)
    email = _alert_email(7, confidence=0.9, last4=None)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.account_id == mine.id


async def test_split_account_history_still_asks(db, sample_user):
    mine, other = await _two_banks(db, sample_user.id)
    await _history(db, sample_user.id, directions=["expense"] * 2, account_id=mine.id)
    await _history(db, sample_user.id, directions=["expense"] * 2, account_id=other.id)
    email = _alert_email(8, confidence=0.9, last4=None)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review" and row.account_id is None


async def test_archived_account_is_not_inferred(db, sample_user):
    mine, _ = await _two_banks(db, sample_user.id)
    await _history(db, sample_user.id, directions=["expense"] * 4, account_id=mine.id)
    await finance_service.update_account(db, sample_user.id, mine, {"is_archived": True})
    await db.commit()
    email = _alert_email(9, confidence=0.9, last4=None)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    rows = [r for r in await _rows(db, sample_user.id) if r.source == "gmail"]
    # The spare account may still be found as the sole HDFC account; never the archived one.
    assert all(r.account_id != mine.id for r in rows)


# --- A shop QR debit is a spend, whatever the model's doubt about its type ------

SHOP_QR = "paytmqr2810050501011abcd@paytm"


def _qr_email(n: int, vpa: str, name: str, *, credit: bool = False) -> corpus.Email:
    """An HDFC UPI alert the model read at low confidence and an unsure type."""
    amount = f"Rs.{230 + n}.00"
    reference = f"63171234{6000 + n}"
    if credit:
        body = (
            f"Dear Customer, {amount} has been credited to your account 4321 by VPA {vpa} "
            f"{name} on 12-11-26. Your UPI transaction reference number is {reference}. "
            "Warm Regards, HDFC Bank"
        )
    else:
        body = (
            f"Dear Customer, {amount} has been debited from account 4321 to VPA {vpa} {name} "
            f"on 12-11-26. Your UPI transaction reference number is {reference}. "
            "Warm Regards, HDFC Bank"
        )
    return corpus.Email(
        id=f"qr-{n}",
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=f"UPI txn alert number {n}",
        dkim="hdfcbank.bank.in",
        received=datetime(2026, 11, 12, 14, 5),
        body=body,
        llm=corpus._alert(  # noqa: SLF001
            kind="upi_alert",
            direction="credit" if credit else "debit",
            transaction_type="income" if credit else "transfer",
            amount=amount,
            account_last4="4321",
            institution="HDFC Bank",
            counterparty=f"{vpa} {name}",
            occurred_on="2026-11-12",
            reference_id=reference,
            title=name.title(),
            confidence=0.5,
        ),
    )


async def test_a_shop_qr_debit_at_low_confidence_posts_as_spending(db, sample_user):
    email = _qr_email(1, SHOP_QR, "FRESH MART")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.direction == "expense"


async def test_money_in_from_a_shop_qr_still_asks(db, sample_user):
    email = _qr_email(2, SHOP_QR, "FRESH MART", credit=True)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"


async def test_a_debit_to_a_personal_vpa_posts_as_spending(db, sample_user):
    email = _qr_email(3, "asha.rao@okhdfcbank", "ASHA RAO")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.direction == "expense"
    assert not row.review_question


async def test_a_debit_to_a_phone_number_vpa_posts_as_spending(db, sample_user):
    email = _qr_email(4, "9876543210@ybl", "RAVI KUMAR")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "posted" and row.direction == "expense"


async def test_money_in_from_a_person_still_asks(db, sample_user):
    email = _qr_email(5, "asha.rao@okhdfcbank", "ASHA RAO", credit=True)
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"
    assert "family" in row.review_question


async def test_a_family_rule_still_wins_over_the_spending_default(db, sample_user):
    await finance_service.create_payee_rule(
        db, sample_user.id, {"match_key": "asha.rao@okhdfcbank ASHA RAO", "direction": "family"}
    )
    await db.commit()
    email = _qr_email(6, "asha.rao@okhdfcbank", "ASHA RAO")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.direction == "family"


async def test_a_debit_to_an_own_account_is_still_money_moved(db, sample_user):
    await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Spare", "kind": "bank", "institution": "HDFC Bank", "last4": "1002"},
    )
    await db.commit()
    email = _qr_email(7, "asha.rao@okhdfcbank", "A/c XX1002")
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]))
    row = await _captured(db, sample_user.id, email.id)
    assert row.direction == "transfer"


async def test_a_person_debit_with_another_doubt_waits_only_on_the_account_question(
    db, sample_user
):
    base = _qr_email(8, "asha.rao@okhdfcbank", "ASHA RAO")
    # No account digits anywhere: the account question stays.
    email = corpus.Email(
        **{
            **base.__dict__,
            "body": base.body.replace("from account 4321 ", ""),
            "llm": {**base.llm, "account_last4": None},
        }
    )
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    row = await _captured(db, sample_user.id, email.id)
    assert row.status == "needs_review"
    assert row.review_question.endswith("yours?")
    assert "family" not in row.review_question
    account = await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Main", "kind": "bank", "institution": "HDFC Bank", "last4": "4321"},
    )
    await finance_service.update_transaction(
        db, sample_user.id, row, {"account_id": account.id, "status": "posted"}
    )
    assert row.status == "posted" and row.direction == "expense"
