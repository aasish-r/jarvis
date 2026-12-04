"""Card bills derived from statements and card rows (#558).

A card's next bill is a Bill on that card: the read statement's total due on its
due date, or the cycle's spends minus refunds while it runs; a payment covers it,
and an archived or unconfirmed card has none. Shaped on the real data of 4 Dec
2026: ICICI ••8003 (statement 12 Nov ₹17,458.97 due 30 Nov, paid 28 Nov by a card
credit leg) and HDFC (statements locked, arriving on the 13th).
"""

import json
from datetime import date, datetime
from itertools import count

from app.domains.finance import card_bills
from app.domains.finance.capture.crypto import encrypt_body
from app.domains.finance.capture.models import FinanceCardStatement, FinanceSourceRecord
from app.domains.finance.models import FinanceAccount, FinanceTransaction

_ids = count(1)
FAR = date(2027, 3, 1)


async def _account(
    db,
    user_id,
    *,
    name,
    kind="credit_card",
    institution=None,
    last4=None,
    archived=False,
    discovered=False,
):
    account = FinanceAccount(
        user_id=user_id,
        name=name,
        kind=kind,
        institution=institution,
        last4=last4,
        balance_minor=0,
        is_archived=archived,
        discovered=discovered,
    )
    db.add(account)
    await db.flush()
    return account


async def _record(db, user_id, *, received_at=None, side=None):
    message_id = f"m{next(_ids)}"
    extraction = encrypt_body(json.dumps({"assessment": {"direction": side}})) if side else None
    record = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id=message_id,
        received_at=received_at,
        extraction_encrypted=extraction,
    )
    db.add(record)
    await db.flush()
    return record


async def _statement(
    db,
    user_id,
    account,
    *,
    status="ok",
    issuer="ICICI Bank",
    received_at,
    period_end=None,
    due_on=None,
    total_due_minor=None,
    account_id=...,
):
    record = await _record(db, user_id, received_at=received_at)
    statement = FinanceCardStatement(
        user_id=user_id,
        source_record_id=record.id,
        issuer=issuer,
        account_id=account.id if account_id is ... else account_id,
        status=status,
        received_at=received_at,
        period_end=period_end,
        due_on=due_on,
        total_due_minor=total_due_minor,
    )
    db.add(statement)
    await db.flush()
    return statement


async def _row(
    db,
    user_id,
    account,
    on,
    amount,
    *,
    direction="expense",
    status="posted",
    cashback=False,
    counter=None,
    side=None,
    counterparty=None,
    flow=None,
    deleted=False,
):
    external_ref = None
    if side is not None:
        external_ref = (await _record(db, user_id, side=side)).external_message_id
    row = FinanceTransaction(
        user_id=user_id,
        account_id=account.id,
        occurred_on=on,
        amount_minor=amount,
        my_share_minor=amount,
        direction=direction,
        status=status,
        cashback=cashback,
        counter_account_id=counter.id if counter is not None else None,
        source="gmail" if external_ref else "manual",
        external_ref=external_ref,
        counterparty=counterparty,
        flow=flow,
        deleted_at=datetime(2026, 12, 1) if deleted else None,
    )
    db.add(row)
    await db.flush()
    return row


async def _icici(db, user_id):
    """ICICI ••8003 with its 12 Nov statement: ₹17,458.97 due 30 Nov."""
    card = await _account(db, user_id, name="ICICI Card", institution="ICICI Bank", last4="8003")
    await _statement(
        db,
        user_id,
        card,
        received_at=datetime(2026, 11, 13, 6, 0),
        period_end=date(2026, 11, 12),
        due_on=date(2026, 11, 30),
        total_due_minor=1_745_897,
    )
    return card


async def _bills(db, user_id, today, through=FAR):
    return await card_bills.bills_for(db, user_id, today=today, through=through)


# --- AC1: a read statement is the card's bill ----------------------------------------


async def test_a_read_statement_is_the_bill_for_its_total_due_on_its_due_date(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)

    [bill] = await _bills(db, uid, date(2026, 11, 20))

    assert bill.id == f"card:{card.id}:2026-11-30"
    assert (bill.kind, bill.state, bill.account_id) == ("card", "due", card.id)
    assert (bill.amount_minor, bill.due_on, bill.due_approx) == (
        1_745_897,
        date(2026, 11, 30),
        False,
    )
    assert (bill.recurrence, bill.is_active, bill.paid_on) == ("none", True, None)
    assert bill.name == "ICICI Card ••8003"


async def test_only_bills_due_inside_the_asked_range_are_returned(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)
    await _row(db, uid, card, date(2026, 11, 18), 50_000)

    within = await _bills(db, uid, date(2026, 11, 20), through=date(2026, 12, 1))
    assert [b.state for b in within] == ["due"]
    both = await _bills(db, uid, date(2026, 11, 20), through=date(2026, 12, 31))
    assert [(b.state, b.due_on) for b in both] == [
        ("due", date(2026, 11, 30)),
        ("running", date(2026, 12, 30)),
    ]


# --- AC2: the running cycle tracks spends minus refunds ------------------------------


async def test_the_running_bill_is_spends_minus_refunds_since_the_close_and_rises(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)
    wallet = await _account(db, uid, name="Amazon Pay", kind="wallet")
    bank = await _account(db, uid, name="HDFC Bank", kind="bank", institution="HDFC Bank")

    await _row(db, uid, card, date(2026, 11, 12), 99_900)  # the closed cycle's last day
    await _row(db, uid, card, date(2026, 11, 20), 4_000_000)
    await _row(db, uid, card, date(2026, 11, 21), 50_000, direction="refund")
    await _row(db, uid, card, date(2026, 11, 22), 10_000, direction="refund", cashback=True)
    await _row(
        db,
        uid,
        card,
        date(2026, 11, 23),
        200_000,
        direction="transfer",
        counter=wallet,
        side="debit",
    )  # a card→wallet load is a spend
    await _row(db, uid, card, date(2026, 11, 24), 30_000, direction="investment")
    await _row(db, uid, card, date(2026, 11, 25), 20_000, direction="family", flow="out")
    # Never part of it: the payment into the card, a waiting row, a deleted row, income,
    # another account's spend.
    await _row(db, uid, card, date(2026, 11, 28), 1_745_897, direction="transfer", side="credit")
    await _row(db, uid, card, date(2026, 11, 26), 70_000, status="needs_review")
    await _row(db, uid, card, date(2026, 11, 26), 80_000, deleted=True)
    await _row(db, uid, card, date(2026, 11, 26), 90_000, direction="income")
    await _row(db, uid, bank, date(2026, 11, 26), 60_000)

    [running] = await _bills(db, uid, date(2026, 12, 4))
    assert running.state == "running"
    assert running.amount_minor == 4_000_000 - 50_000 - 10_000 + 200_000 + 30_000 + 20_000
    assert (running.closes_on, running.due_on, running.due_approx) == (
        date(2026, 12, 12),
        date(2026, 12, 30),
        False,
    )
    assert running.id == f"card:{card.id}:2026-12-30"

    await _row(db, uid, card, date(2026, 12, 4), 419_900)  # a new alert books
    [risen] = await _bills(db, uid, date(2026, 12, 4))
    assert risen.amount_minor == running.amount_minor + 419_900


async def test_a_card_with_nothing_spent_this_cycle_has_no_running_bill(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)
    await _row(db, uid, card, date(2026, 11, 20), 50_000, direction="refund")
    assert await _bills(db, uid, date(2026, 12, 4)) == []


# --- AC3: locked statements still give a cycle from their mail dates -----------------


async def test_locked_statements_take_the_cycle_from_mail_dates_and_the_due_is_about(
    db, sample_user
):
    uid = sample_user.id
    card = await _account(db, uid, name="HDFC Card", institution="HDFC Bank", last4="2210")
    for month in (10, 11):
        await _statement(
            db,
            uid,
            card,
            status="needs_password",
            issuer="HDFC Bank",
            received_at=datetime(2026, month, 13, 6, 0),
        )
    await _row(db, uid, card, date(2026, 11, 12), 10_000)  # closed cycle, due ≈ 2 Dec
    await _row(db, uid, card, date(2026, 11, 13), 4_419_900)

    [bill] = await _bills(db, uid, date(2026, 12, 4))

    assert bill.state == "running" and bill.name == "HDFC Card ••2210"
    assert bill.amount_minor == 4_419_900
    assert bill.closes_on == date(2026, 12, 12)
    assert bill.due_on == date(2027, 1, 1)  # close + 20 days, the gap unknown
    assert bill.due_approx is True


async def test_a_locked_closed_cycle_is_due_for_its_spends_with_the_issuers_usual_gap(
    db, sample_user
):
    uid = sample_user.id
    card = await _account(db, uid, name="HDFC Card", institution="HDFC Bank", last4="2210")
    other = await _account(db, uid, name="HDFC Millennia", institution="HDFC Bank", last4="7001")
    # The issuer's gap comes from another of its cards' read statements: 18 days.
    await _statement(
        db,
        uid,
        other,
        issuer="HDFC Bank",
        received_at=datetime(2026, 9, 6, 6, 0),
        period_end=date(2026, 9, 5),
        due_on=date(2026, 9, 23),
        total_due_minor=100,
    )
    await _statement(
        db,
        uid,
        card,
        status="needs_password",
        issuer="HDFC Bank",
        received_at=datetime(2026, 11, 13, 6, 0),
    )
    await _row(db, uid, card, date(2026, 11, 1), 300_000)
    await _row(db, uid, card, date(2026, 11, 12), 200_000)

    bills = await _bills(db, uid, date(2026, 11, 20))

    [due] = bills
    assert (due.state, due.amount_minor) == ("due", 500_000)
    assert (due.due_on, due.due_approx, due.closes_on) == (date(2026, 11, 30), True, None)


async def test_an_unassigned_statement_mail_counts_for_the_issuers_only_card(db, sample_user):
    uid = sample_user.id
    card = await _account(db, uid, name="HDFC Card", institution="HDFC Bank", last4="2210")
    await _statement(
        db,
        uid,
        card,
        status="needs_password",
        issuer="HDFC Bank",
        received_at=datetime(2026, 11, 13, 6, 0),
        account_id=None,
    )
    await _row(db, uid, card, date(2026, 11, 20), 100_000)

    [bill] = await _bills(db, uid, date(2026, 12, 4))
    assert (bill.state, bill.closes_on, bill.due_approx) == ("running", date(2026, 12, 12), True)


async def test_a_card_with_no_statement_and_no_mail_has_no_bill(db, sample_user):
    uid = sample_user.id
    card = await _account(db, uid, name="Axis Card", institution="Axis Bank", last4="1111")
    await _row(db, uid, card, date(2026, 11, 20), 100_000)
    assert await _bills(db, uid, date(2026, 12, 4)) == []


# --- AC4: a payment covers the bill; past due with none it stops counting ------------


async def test_the_cards_payment_received_leg_marks_the_statement_bill_paid(db, sample_user):
    """The real ICICI case: paid 28 Nov by a card credit leg of exactly the total."""
    uid = sample_user.id
    card = await _icici(db, uid)
    await _row(db, uid, card, date(2026, 11, 28), 1_745_897, direction="transfer", side="credit")

    [bill] = await _bills(db, uid, date(2026, 11, 29))
    assert (bill.state, bill.paid_on, bill.amount_minor) == ("paid", date(2026, 11, 28), 1_745_897)

    # On 4 Dec its due date has passed: only the running cycle remains (nothing spent).
    assert await _bills(db, uid, date(2026, 12, 4)) == []


async def test_a_bank_transfer_into_the_card_covers_the_bill_in_parts(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)
    bank = await _account(db, uid, name="HDFC Bank", kind="bank", institution="HDFC Bank")
    await _row(db, uid, bank, date(2026, 11, 15), 1_000_000, direction="transfer", counter=card)
    assert (await _bills(db, uid, date(2026, 11, 20)))[0].state == "due"

    await _row(db, uid, bank, date(2026, 11, 22), 745_897, direction="transfer", counter=card)
    [bill] = await _bills(db, uid, date(2026, 11, 25))
    assert (bill.state, bill.paid_on) == ("paid", date(2026, 11, 22))


async def test_a_cred_debit_of_the_same_amount_pays_it_and_another_amount_does_not(db, sample_user):
    uid = sample_user.id
    await _icici(db, uid)
    bank = await _account(db, uid, name="HDFC Bank", kind="bank", institution="HDFC Bank")
    await _row(db, uid, bank, date(2026, 11, 26), 1_745_800, counterparty="CRED Club")
    assert (await _bills(db, uid, date(2026, 11, 27)))[0].state == "due"

    await _row(
        db,
        uid,
        bank,
        date(2026, 11, 27),
        1_745_897,
        counterparty="CRED Club",
        status="needs_review",
    )
    [bill] = await _bills(db, uid, date(2026, 11, 28))
    assert (bill.state, bill.paid_on) == ("paid", date(2026, 11, 27))


async def test_a_payment_before_the_statement_closed_does_not_pay_it(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)
    await _row(db, uid, card, date(2026, 11, 10), 1_745_897, direction="transfer", side="credit")
    assert (await _bills(db, uid, date(2026, 11, 20)))[0].state == "due"


async def test_an_unpaid_statement_bill_stops_counting_after_its_due_date(db, sample_user):
    uid = sample_user.id
    await _icici(db, uid)
    assert [b.state for b in await _bills(db, uid, date(2026, 11, 30))] == ["due"]
    assert await _bills(db, uid, date(2026, 12, 1)) == []


# --- AC10: archived and unconfirmed cards have no bill -------------------------------


async def test_archived_and_unconfirmed_cards_count_no_bill(db, sample_user):
    uid = sample_user.id
    for archived, discovered, last4 in ((True, False, "1001"), (False, True, "1002")):
        card = await _account(
            db,
            uid,
            name="ICICI Card",
            institution="ICICI Bank",
            last4=last4,
            archived=archived,
            discovered=discovered,
        )
        await _statement(
            db,
            uid,
            card,
            received_at=datetime(2026, 11, 13, 6, 0),
            period_end=date(2026, 11, 12),
            due_on=date(2026, 11, 30),
            total_due_minor=500_000,
        )
        await _row(db, uid, card, date(2026, 11, 20), 100_000)

    assert await _bills(db, uid, date(2026, 11, 20)) == []


# --- The cycle arithmetic -------------------------------------------------------------


def test_closes_repeat_monthly_on_the_anchor_day_clamped():
    anchor = date(2026, 1, 31)
    assert card_bills.last_and_next_close(anchor, date(2026, 3, 5)) == (
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
    )
    # A close day's own spends are in its cycle: on the close day it is the next close.
    assert card_bills.last_and_next_close(date(2026, 11, 12), date(2026, 12, 12)) == (
        date(2026, 10, 12),
        date(2026, 11, 12),
        date(2026, 12, 12),
    )


def test_a_clamped_close_never_drifts_the_cycle():
    # Closes on the 30th; the newest statement is February's (28 Feb).
    assert card_bills.last_and_next_close(date(2026, 2, 28), date(2026, 4, 10), 30) == (
        date(2026, 2, 28),
        date(2026, 3, 30),
        date(2026, 4, 30),
    )


async def test_the_close_day_comes_from_several_statements(db, sample_user):
    uid = sample_user.id
    card = await _account(db, uid, name="ICICI Card", institution="ICICI Bank", last4="8003")
    for end, due in (
        (date(2026, 1, 30), date(2026, 2, 17)),
        (date(2026, 2, 28), date(2026, 3, 18)),
    ):
        await _statement(
            db,
            uid,
            card,
            issuer="ICICI Bank",
            received_at=datetime.combine(end, datetime.min.time()),
            period_end=end,
            due_on=due,
            total_due_minor=100,
        )
    await _row(db, uid, card, date(2026, 3, 29), 50_000)  # the 29th: still March's cycle
    bills = await _bills(db, uid, date(2026, 3, 29))
    running = next(b for b in bills if b.state == "running")
    assert running.closes_on == date(2026, 3, 30)


async def test_a_transfer_on_the_card_with_no_readable_evidence_never_raises_the_bill(
    db, sample_user
):
    uid = sample_user.id
    card = await _icici(db, uid)
    await _row(db, uid, card, date(2026, 11, 20), 300_000)
    await _row(db, uid, card, date(2026, 11, 21), 2_500_000, direction="transfer")  # typed by hand
    await _row(db, uid, card, date(2026, 11, 22), 40_000, direction="transfer", side="debit")
    bills = await _bills(db, uid, date(2026, 11, 25))
    running = next(b for b in bills if b.state == "running")
    assert running.amount_minor == 340_000  # the spend and the wallet load, not the typed one


async def test_a_closed_cycle_projected_from_spends_reads_about(db, sample_user):
    uid = sample_user.id
    card = await _icici(db, uid)  # read statement closed 12 Nov
    await _row(db, uid, card, date(2026, 11, 20), 300_000)
    # 15 Dec: the 12 Dec close's statement is not read yet.
    bills = await _bills(db, uid, date(2026, 12, 15))
    closed = next(b for b in bills if b.state == "due")
    assert (closed.amount_minor, closed.due_approx) == (300_000, True)
