"""Merchant receipts enrich bank debits, at the pipeline seam (#356).

SYNTHETIC: every email is invented, modelled on the shapes real banks and
merchants send (see ``finance_email_corpus``). Each case stores the emails as the
Gmail sync does, runs the extraction pass with the model replaced by a recorded
answer, and asserts what the ledger and the row's evidence show.
"""

from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import select, update

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline, processor, receipts
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import (
    _head_name,
    _own,
    _record,
    _rows,
    _store,
)


def _card_debit(id_, amount, merchant, day=12, hour=15, descriptor=None):
    """A synthetic HDFC card alert for a debit at ``descriptor`` (as printed)."""
    descriptor = descriptor or merchant
    rupees = f"Rs.{amount:,.2f}"
    return corpus.Email(
        id=id_,
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=f"Alert : Update on your HDFC Bank Credit Card {id_}",
        dkim="hdfcbank.bank.in",
        received=datetime(2026, 11, day, hour, 0),
        body=(
            f"Dear Card Member, Thank you for using your HDFC Bank Credit Card ending 2210 "
            f"for {rupees} at {descriptor} on {day:02d}-11-2026 {hour:02d}:00:02. "
            f"Authorization code:- 0{day}{hour}{int(amount)}. This is a system generated mail."
        ),
        llm=corpus._alert(
            kind="card_alert",
            amount=rupees,
            account_last4="2210",
            institution="HDFC Bank",
            merchant=descriptor,
            counterparty=descriptor,
            occurred_on=f"2026-11-{day:02d}",
            reference_id=f"0{day}{hour}{int(amount)}",
            title=f"{merchant} order",
            confidence=0.95,
        ),
    )


def _swiggy_receipt(id_="rcpt-swiggy", total=459, day=12, dkim="swiggy.in", head="Dining"):
    amount = f"₹{total:,.2f}"
    return replace(
        corpus.SWIGGY_RECEIPT,
        id=id_,
        subject=f"Your Swiggy order {id_} was delivered",
        dkim=dkim,
        sender=f"Swiggy <noreply@{dkim}>",
        received=datetime(2026, 11, day, 14, 40),
        body=(
            "Order delivered! Paradise Biryani, Banjara Hills. Chicken Dum Biryani x 1, "
            f"Double Ka Meetha x 1. Grand Total {amount}. Paid via UPI."
        ),
        llm={
            "kind": "merchant_receipt",
            "head": head,
            "tags": ["biryani"],
            "receipt": {
                "merchant": "Paradise Biryani",
                "order_total": amount,
                "order_date": f"2026-11-{day:02d}",
                "items_summary": "Paradise biryani, 2 items",
                "place": "Hyderabad",
            },
        },
    )


async def _evidence(db, user_id, row):
    return await finance_service.transaction_evidence(db, user_id, row)


async def _pass(db, user_id, *emails):
    await _own(db, user_id, *emails)
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(emails=list(emails)))


async def _links(db, record_id):
    result = await db.execute(
        select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.source_record_id == record_id)
    )
    return result.scalars().all()


async def test_receipt_then_debit_enriches_the_row(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _swiggy_receipt())
    assert await _rows(db, uid) == []  # a receipt never books

    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY"))
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy: Paradise biryani, 2 items"
    assert await _head_name(db, uid, row.head_id) == "Dining"
    assert row.tags == ["biryani"] and row.place == "Hyderabad"
    assert (row.amount_minor, row.my_share_minor, row.direction, row.status) == (
        45900,
        45900,
        "expense",
        "posted",
    )
    assert row.user_edited is False
    (item,) = [e for e in await _evidence(db, uid, row) if e.kind == "merchant_receipt"]
    assert item.summary == "Swiggy receipt · Paradise biryani, 2 items"


async def test_debit_then_receipt_enriches_the_row(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="PYU*Swiggy"))
    await _pass(db, uid, _swiggy_receipt())
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy: Paradise biryani, 2 items"
    assert {e.kind for e in await _evidence(db, uid, row)} == {"card_alert", "merchant_receipt"}


async def test_amount_mismatch_does_not_enrich(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 450, "Swiggy", descriptor="RAZ*SWIGGY"))
    await _pass(db, uid, _swiggy_receipt(total=459))
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy order"
    assert row.tags == [] and row.place is None


async def test_other_merchant_with_same_amount_does_not_enrich(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 459, "Sri Sita", descriptor="SRI SITA RAMA FUELS"))
    await _pass(db, uid, _swiggy_receipt())
    (row,) = await _rows(db, uid)
    assert row.title == "Sri Sita order"


async def test_two_same_amount_debits_pick_the_closest_day(db, sample_user):
    uid = sample_user.id
    near = _card_debit("debit-near", 459, "Swiggy", day=12, descriptor="RAZ*SWIGGY")
    far = _card_debit("debit-far", 459, "Swiggy", day=14, hour=9, descriptor="RAZ*SWIGGY")
    await _pass(db, uid, near, far)
    await _pass(db, uid, _swiggy_receipt(day=12))
    rows = {row.external_ref: row for row in await _rows(db, uid)}
    assert rows["debit-near"].title == "Swiggy: Paradise biryani, 2 items"
    assert rows["debit-far"].title == "Swiggy order"


async def test_two_same_amount_debits_on_a_tie_do_not_enrich(db, sample_user):
    uid = sample_user.id
    before = _card_debit("debit-before", 459, "Swiggy", day=11, descriptor="RAZ*SWIGGY")
    after = _card_debit("debit-after", 459, "Swiggy", day=13, descriptor="RAZ*SWIGGY")
    await _pass(db, uid, before, after)
    await _pass(db, uid, _swiggy_receipt(day=12))
    assert {row.title for row in await _rows(db, uid)} == {"Swiggy order"}
    record = await _record(db, uid, "rcpt-swiggy")
    assert await _links(db, record.id) == []


async def test_user_edited_row_is_untouched(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY"))
    (row,) = await _rows(db, uid)
    await finance_service.update_transaction(db, uid, row, {"title": "Dinner with Ravi"})
    await db.commit()
    await _pass(db, uid, _swiggy_receipt())
    (row,) = await _rows(db, uid)
    assert row.user_edited is True
    assert row.title == "Dinner with Ravi" and row.tags == [] and row.place is None
    assert all(e.kind != "merchant_receipt" for e in await _evidence(db, uid, row))


async def test_untrusted_sender_receipt_is_ignored(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY"))
    await _pass(db, uid, _swiggy_receipt(dkim="swiggy-offers.example.com"))
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy order"


async def test_unverified_total_is_ignored(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY"))
    liar = _swiggy_receipt()
    liar = replace(liar, body=liar.body.replace("₹459.00", "₹120.00"))  # the model says 459
    await _pass(db, uid, liar)
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy order"


async def test_idempotent_and_never_a_second_link(db, sample_user):
    uid = sample_user.id
    receipt = _swiggy_receipt()
    debit = _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY")
    await _pass(db, uid, receipt)
    await _pass(db, uid, debit)
    await processor.process_pending(db, uid, llm=corpus.RecordedLLM(emails=[receipt, debit]))
    await receipts.backfill(db, uid)
    await db.commit()
    (row,) = await _rows(db, uid)
    record = await _record(db, uid, "rcpt-swiggy")
    (link,) = await _links(db, record.id)
    assert link.transaction_id == row.id
    assert len([e for e in await _evidence(db, uid, row) if e.kind == "merchant_receipt"]) == 1


async def test_old_unmatched_receipt_stays_evidence_only(db, sample_user):
    uid = sample_user.id
    await _pass(db, uid, _swiggy_receipt())
    record = await _record(db, uid, "rcpt-swiggy")
    record.created_at = pipeline.utcnow() - timedelta(days=9)
    await db.commit()
    await _pass(db, uid, _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY"))
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy order"


async def test_backfill_matches_receipts_and_debits_stored_before(db, sample_user):
    """Rows and receipts already in the ledger when this ships get matched once."""
    uid = sample_user.id
    await _pass(
        db, uid, _swiggy_receipt(), _card_debit("debit-1", 459, "Swiggy", descriptor="RAZ*SWIGGY")
    )
    # Simulate the pre-#356 state: no link, receipt captured long ago, row plain.
    record = await _record(db, uid, "rcpt-swiggy")
    for link in await _links(db, record.id):
        await db.delete(link)
    (row,) = await _rows(db, uid)
    row.title, row.tags, row.place = "Swiggy order", [], None
    await db.execute(
        update(FinanceSourceRecord)
        .where(FinanceSourceRecord.kind == "merchant_receipt")
        .values(
            created_at=pipeline.utcnow() - timedelta(days=30),
            parse_note="Receipt kept to enrich the matching payment.",
        )
    )
    await db.commit()
    assert await receipts.backfill(db, uid) == 1
    await db.commit()
    (row,) = await _rows(db, uid)
    assert row.title == "Swiggy: Paradise biryani, 2 items"
    assert await receipts.backfill(db, uid) == 0  # idempotent
    assert len((await db.execute(select(FinanceTransaction))).scalars().all()) == 1
