"""Available until payday and after salary, with card bills as Bills (#558).

``service.get_overview`` lists the declared Bills and the card bills due before payday
in one list and subtracts them (never a card balance); "after salary" adds the salary
and sets aside the Bills of the window after payday. ``finance.summary`` states the
after-salary figure and renders the same sum in the ``finance.overview`` Pane.

Shaped on 4 Dec 2026, payday the 29th: until payday is 4 Dec → 29 Dec, after salary
29 Dec → 29 Jan.
"""

import json
from datetime import date, datetime
from itertools import count

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SummaryInput
from app.domains.finance import salary, service
from app.domains.finance.capture.crypto import encrypt_body
from app.domains.finance.capture.models import FinanceCardStatement, FinanceSourceRecord
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.schemas import WindowResponse

DAY = date(2026, 12, 4)
PAYDAY = date(2026, 12, 29)
NEXT_PAYDAY = date(2027, 1, 29)
BUFFER = 1_000_000  # the default ₹10,000
SALARY = 24_700_000  # ₹2,47,000, seen 27 Nov
_ids = count(1)


async def _account(db, uid, *, name, kind, balance, institution=None, last4=None):
    account = FinanceAccount(
        user_id=uid,
        name=name,
        kind=kind,
        institution=institution,
        last4=last4,
        balance_minor=balance,
    )
    db.add(account)
    await db.flush()
    return account


async def _record(db, uid, *, received_at=None, side=None):
    extraction = encrypt_body(json.dumps({"assessment": {"direction": side}})) if side else None
    record = FinanceSourceRecord(
        user_id=uid,
        source="gmail",
        external_message_id=f"after-salary-{next(_ids)}",
        received_at=received_at,
        extraction_encrypted=extraction,
    )
    db.add(record)
    await db.flush()
    return record


async def _card_with_statement(db, uid, *, balance=4_500_000):
    """ICICI ••8003: statement closed 22 Nov, ₹20,000 due 10 Dec (before payday).

    Its balance (₹45,000) is deliberately not the bill: Available never reads it.
    """
    card = await _account(
        db,
        uid,
        name="ICICI Card",
        kind="credit_card",
        balance=balance,
        institution="ICICI Bank",
        last4="8003",
    )
    received = datetime(2026, 11, 23, 6, 0)
    record = await _record(db, uid, received_at=received)
    db.add(
        FinanceCardStatement(
            user_id=uid,
            source_record_id=record.id,
            issuer="ICICI Bank",
            account_id=card.id,
            status="ok",
            received_at=received,
            period_end=date(2026, 11, 22),
            due_on=date(2026, 12, 10),
            total_due_minor=2_000_000,
        )
    )
    await db.flush()
    return card


async def _row(db, uid, account, on, amount, *, direction="expense", counter=None):
    row = FinanceTransaction(
        user_id=uid,
        account_id=account.id,
        occurred_on=on,
        amount_minor=amount,
        my_share_minor=amount,
        direction=direction,
        status="posted",
        counter_account_id=counter.id if counter is not None else None,
        source="manual",
    )
    db.add(row)
    await db.flush()
    return row


async def _bill(db, uid, name, amount, due_on, recurrence):
    return await service.create_bill(
        db,
        uid,
        {"name": name, "amount_minor": amount, "due_on": due_on, "recurrence": recurrence},
    )


async def _the_month(db, uid):
    """The bank, the card with a read statement and a running cycle, and declared Bills
    in both windows."""
    bank = await _account(
        db, uid, name="HDFC Bank", kind="bank", balance=30_000_000, institution="HDFC Bank"
    )
    card = await _card_with_statement(db, uid)
    # The running cycle (after the 22 Nov close): ₹44,199 so far, closes 22 Dec, due 9 Jan.
    await _row(db, uid, card, date(2026, 11, 25), 4_000_000)
    await _row(db, uid, card, date(2026, 12, 2), 469_900)
    await _row(db, uid, card, date(2026, 12, 3), 50_000, direction="refund")
    await _bill(db, uid, "Rent", 2_500_000, date(2026, 11, 5), "monthly")  # 5 Dec, 5 Jan
    await _bill(db, uid, "Insurance", 500_000, date(2027, 1, 15), "none")  # after payday only
    await _bill(db, uid, "Repair", 100_000, date(2026, 12, 1), "none")  # overdue: now only
    return bank, card


def _rows(bills):
    return [(row.kind, row.name, row.due_on, row.amount_minor, row.state) for row in bills]


# --- AC5: one list per window, card bills and declared Bills together -----------------


async def test_card_bills_join_bills_due_and_after_salary_adds_the_salary(db, sample_user):
    uid = sample_user.id
    _, card = await _the_month(db, uid)
    await salary.record(db, uid, amount_minor=SALARY, seen_on=date(2026, 11, 27), stated=False)

    overview = await service.get_overview(db, uid, as_of=DAY)

    assert overview.window == WindowResponse(start=DAY, end=PAYDAY)
    assert _rows(overview.bills) == [
        ("bill", "Repair", date(2026, 12, 1), 100_000, "due"),
        ("bill", "Rent", date(2026, 12, 5), 2_500_000, "due"),
        ("card", "ICICI Card ••8003", date(2026, 12, 10), 2_000_000, "due"),
    ]
    components = overview.components
    # The card's bill, not its ₹45,000 balance; declared Bills apart.
    assert components.card_dues_minor == 2_000_000
    assert components.bills_due_minor == 2_600_000
    assert overview.available_minor == 30_000_000 - 2_000_000 - 2_600_000 - BUFFER

    after = overview.after_salary
    assert after.window == WindowResponse(start=PAYDAY, end=NEXT_PAYDAY)
    assert (after.salary_minor, after.salary_seen_on, after.salary_stated) == (
        SALARY,
        date(2026, 11, 27),
        False,
    )
    running = 4_000_000 + 469_900 - 50_000
    assert _rows(after.bills) == [
        ("bill", "Rent", date(2027, 1, 5), 2_500_000, "due"),
        ("card", "ICICI Card ••8003", date(2027, 1, 9), running, "running"),
        ("bill", "Insurance", date(2027, 1, 15), 500_000, "due"),
    ]
    assert after.bills[1].closes_on == date(2026, 12, 22)
    assert after.bills[1].account_id == card.id
    assert after.bills_due_minor == 2_500_000 + running + 500_000
    assert after.available_minor == overview.available_minor + SALARY - after.bills_due_minor


async def test_with_no_salary_after_salary_has_no_figure_but_still_lists_its_bills(db, sample_user):
    uid = sample_user.id
    await _the_month(db, uid)

    after = (await service.get_overview(db, uid, as_of=DAY)).after_salary

    assert after.salary_minor is None
    assert after.salary_seen_on is None
    assert after.available_minor is None
    assert [row.name for row in after.bills] == ["Rent", "ICICI Card ••8003", "Insurance"]


async def test_a_salary_that_landed_before_payday_is_shown_not_added_twice(db, sample_user):
    uid = sample_user.id
    await _the_month(db, uid)
    # Paid on the last working day, 26 Dec: on 27 Dec it is already money on hand.
    await salary.record(db, uid, amount_minor=SALARY, seen_on=date(2026, 12, 26), stated=False)

    overview = await service.get_overview(db, uid, as_of=date(2026, 12, 27))

    after = overview.after_salary
    assert after.salary_landed is True
    assert after.salary_minor == SALARY
    assert after.available_minor == overview.available_minor - after.bills_due_minor


async def test_a_backdated_read_never_uses_a_salary_first_seen_later(db, sample_user):
    uid = sample_user.id
    await _the_month(db, uid)
    await salary.record(db, uid, amount_minor=SALARY, seen_on=date(2026, 11, 27), stated=False)

    after = (await service.get_overview(db, uid, as_of=date(2026, 10, 15))).after_salary

    assert (after.salary_minor, after.available_minor, after.salary_landed) == (None, None, False)


async def test_a_card_balance_alone_never_lowers_available(db, sample_user):
    uid = sample_user.id
    await _account(db, uid, name="HDFC Bank", kind="bank", balance=10_000_000)
    # A card with a balance but no statement and no mail: no cycle is known, no bill.
    await _account(db, uid, name="Axis Card", kind="credit_card", balance=7_500_000)

    overview = await service.get_overview(db, uid, as_of=DAY)

    assert overview.components.card_dues_minor == 0
    assert overview.bills == []
    assert overview.available_minor == 10_000_000 - BUFFER


# --- AC9: a card bill paid from the bank moves Available only through the bank -------


async def test_paying_the_card_bill_from_the_bank_leaves_available_unchanged(db, sample_user):
    uid = sample_user.id
    bank = await _account(db, uid, name="HDFC Bank", kind="bank", balance=30_000_000)
    card = await _card_with_statement(db, uid)

    before = await service.get_overview(db, uid, as_of=DAY)
    assert before.components.card_dues_minor == 2_000_000
    assert before.available_minor == 30_000_000 - 2_000_000 - BUFFER

    # The owner pays the ₹20,000 from the bank on 3 Dec: the bank balance drops by it
    # and the card's balance falls with it.
    await _row(db, uid, bank, date(2026, 12, 3), 2_000_000, direction="transfer", counter=card)
    bank.balance_minor = 28_000_000
    card.balance_minor = 2_500_000
    await db.flush()

    after = await service.get_overview(db, uid, as_of=DAY)
    [paid] = after.bills
    assert (paid.kind, paid.state, paid.paid_on) == ("card", "paid", date(2026, 12, 3))
    assert after.components.card_dues_minor == 0
    assert after.components.money_on_hand_minor == 28_000_000
    # Lowered once (by the bank's own drop), never again by the bill.
    assert after.available_minor == before.available_minor


# --- AC8: the Assistant answers from the same sum ------------------------------------


def _summary():
    capability = build_default_registry().get("finance.summary")
    assert capability is not None
    return capability


async def test_finance_summary_states_the_after_salary_figure_and_renders_the_sum(db, sample_user):
    uid = sample_user.id
    await _the_month(db, uid)
    await salary.record(db, uid, amount_minor=SALARY, seen_on=date(2026, 11, 27), stated=False)
    context = CapabilityContext(db=db, user_id=uid, today=DAY)

    result = await _summary().run(context, SummaryInput())

    overview = await service.get_overview(db, uid, as_of=DAY)
    after = overview.after_salary
    output = result.output
    assert output["after_salary"]["available_minor"] == after.available_minor
    assert after.available_minor == 41_680_100
    assert output["after_salary_label"] == (
        "₹4,16,801 left after salary on 29 Dec, once ₹74,199 of Bills due by 29 Jan are set aside"
    )
    [pane] = [view for view in result.views if view.component_id == "finance.overview"]
    assert pane.params["after_salary"] == output["after_salary"]
    assert pane.params["available_minor"] == overview.available_minor


async def test_finance_summary_says_after_salary_waits_for_the_first_payday(db, sample_user):
    context = CapabilityContext(db=db, user_id=sample_user.id, today=DAY)

    result = await _summary().run(context, SummaryInput())

    assert result.output["after_salary_label"] == "after salary: waiting for the first payday"
    assert result.output["after_salary"]["available_minor"] is None
