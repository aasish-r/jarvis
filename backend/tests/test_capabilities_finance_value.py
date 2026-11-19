"""Value links and benefit rules through the Assistant's tools (#520), with undo."""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SetBillInput, SummaryInput, UpdateExpenseInput
from app.domains.finance import service

DAY = date(2026, 11, 19)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=DAY)


async def _undo(context, result):
    undo = _capability(result.undo.capability)
    return await undo.run(context, undo.input_schema.model_validate(result.undo.params))


async def _update(context, **fields):
    return await _capability("finance.update_expense").run(context, UpdateExpenseInput(**fields))


async def _set_bill(context, **fields):
    return await _capability("finance.set_bill").run(context, SetBillInput(**fields))


async def _expense(db, user):
    return await service.create_transaction(
        db,
        user.id,
        {
            "occurred_on": date(2026, 11, 5),
            "amount_minor": 90_000,
            "my_share_minor": 90_000,
            "direction": "expense",
            "merchant": "Pantaloons",
        },
    )


async def _bill(db, user, **extra):
    return await service.create_bill(
        db,
        user.id,
        {
            "name": "Club",
            "amount_minor": 50_000,
            "due_on": date(2026, 11, 25),
            "recurrence": "monthly",
            **extra,
        },
    )


async def test_value_from_links_by_name_and_undo_removes_it(db, sample_user):
    context = _context(db, sample_user)
    tx = await _expense(db, sample_user)
    await _bill(db, sample_user)

    result = await _update(
        context, expense_id=tx.id, value_from="club", value_amount=250, value_kind="earned"
    )

    link = await service.get_transaction_value_link(db, sample_user.id, tx)
    assert (link.bill_name, link.kind, link.amount_minor) == ("Club", "earned", 25_000)
    assert "earned" in result.output["summary"]

    await _undo(context, result)

    assert await service.get_transaction_value_link(db, sample_user.id, tx) is None


async def test_relinking_undoes_to_the_earlier_link_and_empty_unlinks_with_undo(db, sample_user):
    context = _context(db, sample_user)
    tx = await _expense(db, sample_user)
    first = await _bill(db, sample_user)
    second = await _bill(db, sample_user, name="Other club")
    await _update(context, expense_id=tx.id, value_from=first.id, value_amount=100)

    moved = await _update(
        context, expense_id=tx.id, value_from="Other club", value_amount=40, value_kind="earned"
    )
    link = await service.get_transaction_value_link(db, sample_user.id, tx)
    assert (link.bill_id, link.kind) == (second.id, "earned")
    await _undo(context, moved)
    link = await service.get_transaction_value_link(db, sample_user.id, tx)
    assert (link.bill_id, link.kind, link.amount_minor) == (first.id, "saved", 10_000)

    cleared = await _update(context, expense_id=tx.id, value_from="")
    assert await service.get_transaction_value_link(db, sample_user.id, tx) is None
    await _undo(context, cleared)
    link = await service.get_transaction_value_link(db, sample_user.id, tx)
    assert (link.bill_id, link.amount_minor) == (first.id, 10_000)


async def test_value_link_mistakes_are_refused(db, sample_user):
    context = _context(db, sample_user)
    tx = await _expense(db, sample_user)
    await _bill(db, sample_user)
    await _bill(db, sample_user)  # two Bills named Club

    with pytest.raises(ValueError, match="not found"):
        await _update(context, expense_id=tx.id, value_from="Nope", value_amount=1)
    with pytest.raises(ValueError, match="Several Bills"):
        await _update(context, expense_id=tx.id, value_from="Club", value_amount=1)
    with pytest.raises(ValueError, match="value_amount"):
        await _update(
            context,
            expense_id=tx.id,
            value_from=(await service.list_bills(db, sample_user.id))[0].id,
        )
    with pytest.raises(ValueError, match="value_from"):
        await _update(context, expense_id=tx.id, value_amount=5)


async def test_set_bill_writes_a_benefit_rule_and_undo_puts_it_back(db, sample_user):
    context = _context(db, sample_user)
    created = await _set_bill(
        context,
        name="Pantaloons club",
        amount=500,
        due_on=date(2026, 11, 25),
        recurrence="monthly",
        benefit_percent=10,
        benefit_payee="Pantaloons",
    )
    (bill,) = await service.list_bills(db, sample_user.id)
    assert bill.benefit_rule == {
        "kind": "percent_off",
        "rate": 0.1,
        "payee_match_key": "pantaloons",
    }

    changed = await _set_bill(context, bill_id=bill.id, benefit_percent=20)
    await db.refresh(bill)
    assert bill.benefit_rule["rate"] == 0.2
    assert bill.benefit_rule["payee_match_key"] == "pantaloons"
    await _undo(context, changed)
    await db.refresh(bill)
    assert bill.benefit_rule["rate"] == 0.1

    await _set_bill(context, bill_id=bill.id, benefit_percent=0)
    await db.refresh(bill)
    assert bill.benefit_rule is None
    assert created.undo is not None


async def test_a_half_a_benefit_is_refused(db, sample_user):
    context = _context(db, sample_user)
    await _bill(db, sample_user)
    with pytest.raises(ValueError, match="both"):
        await _set_bill(context, name="Club", benefit_percent=10)


async def test_summary_tracked_bills_carry_the_value_ledger(db, sample_user, monkeypatch):
    async def fake_today(db_, user_id):
        return DAY

    monkeypatch.setattr(service, "today", fake_today)
    uid = sample_user.id
    bill = await _bill(
        db,
        sample_user,
        payee_match_key="pantaloons club",
        benefit_rule={"kind": "percent_off", "rate": 0.1, "payee_match_key": "pantaloons"},
    )
    await _expense(db, sample_user)
    assert bill.id

    result = await _capability("finance.summary").run(
        _context(db, sample_user), SummaryInput(as_of=DAY)
    )

    (tracked,) = result.output["tracked_bills"]
    assert "got back ₹100" in tracked["value_label"]
    assert "saved ₹100" in tracked["value_label"]
    assert uid
