"""A merchant receipt enriches an Amazon Pay wallet expense like a bank debit (#544 AC4).

SYNTHETIC: the e-ticket is invented. The wallet row is booked through the service as
the Amazon Pay capture books it; the receipt then goes through the processor pass and
the receipts hook it calls.
"""

from dataclasses import replace
from datetime import date, datetime

from app.domains.finance import service as finance_service
from app.domains.finance.capture import processor, receipts
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _head_name, _record, _rows, _store
from tests.domains.test_finance_receipt_enrichment import _evidence


def _irctc_receipt(id_="rcpt-irctc", day=23):
    return replace(
        corpus.SWIGGY_RECEIPT,
        id=id_,
        subject="Booking confirmation: e-ticket",
        dkim="irctc.co.in",
        sender="IRCTC <ticketadmin@irctc.co.in>",
        received=datetime(2026, 11, day, 14, 40),
        body="Your e-ticket is booked. Journey 25-11-2026. Total Fare ₹488.31. Paid via Amazon Pay.",
        llm={
            "kind": "merchant_receipt",
            "head": "Travel",
            "tags": ["train"],
            "receipt": {
                "merchant": "IRCTC",
                "order_total": "₹488.31",
                "order_date": f"2026-11-{day:02d}",
                "items_summary": "Hyderabad to Pune, 1 passenger",
                "place": None,
            },
        },
    )


async def _wallet_expense(db, user_id, *, merchant="IRCTC APP.", amount_minor=48831):
    wallet = await finance_service.create_account(
        db, user_id, {"name": "Amazon Pay", "kind": "wallet", "institution": "Amazon Pay"}
    )
    await finance_service.ensure_default_heads(db, user_id)
    await finance_service.create_transaction(
        db,
        user_id,
        {
            "account_id": wallet.id,
            "direction": "expense",
            "amount_minor": amount_minor,
            "occurred_on": date(2026, 11, 23),
            "title": merchant,
            "merchant": merchant,
            "counterparty": merchant,
            "source": "gmail",
            "external_ref": "amazonpay-P04-1",
        },
    )
    await db.commit()


async def _receive(db, user_id, email):
    await _store(db, user_id, email)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(emails=[email]))


async def test_irctc_receipt_enriches_the_amazon_pay_wallet_row(db, sample_user):
    uid = sample_user.id
    await _wallet_expense(db, uid)
    await _receive(db, uid, _irctc_receipt())
    (row,) = await _rows(db, uid)
    assert row.title == "IRCTC: Hyderabad to Pune, 1 passenger"
    assert await _head_name(db, uid, row.head_id) == "Travel"
    assert row.tags == ["train"]
    assert (row.amount_minor, row.direction) == (48831, "expense")
    (item,) = [e for e in await _evidence(db, uid, row) if e.kind == "merchant_receipt"]
    assert item.summary == "IRCTC receipt · Hyderabad to Pune, 1 passenger"


async def test_the_receipts_hook_matches_a_waiting_receipt_to_a_new_wallet_row(db, sample_user):
    uid = sample_user.id
    await _receive(db, uid, _irctc_receipt())  # nothing to match yet
    await _wallet_expense(db, uid)
    (row,) = await _rows(db, uid)
    record = await _record(db, uid, "rcpt-irctc")
    await receipts.after_write(db, uid, record, transaction_id=row.id)
    await db.commit()
    (row,) = await _rows(db, uid)
    assert row.title == "IRCTC: Hyderabad to Pune, 1 passenger"


async def test_a_receipt_for_another_amount_leaves_the_wallet_row_alone(db, sample_user):
    uid = sample_user.id
    await _wallet_expense(db, uid, amount_minor=50000)
    await _receive(db, uid, _irctc_receipt())
    (row,) = await _rows(db, uid)
    assert row.title == "IRCTC APP."
