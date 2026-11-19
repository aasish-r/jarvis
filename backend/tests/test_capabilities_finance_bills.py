"""The Bill write tool (#519): create, change and stop a Bill, each undoable.

Drives the registered Capabilities (the path the Conversation uses). The summary
read carries every Bill so the model can pick a ``bill_id`` or a name.
"""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.finance import SetBillInput, SummaryInput
from app.domains.finance import service

DAY = date(2026, 10, 30)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=DAY)


async def _set(context, **fields):
    return await _capability("finance.set_bill").run(context, SetBillInput(**fields))


async def _undo(context, result):
    undo = _capability(result.undo.capability)
    return await undo.run(context, undo.input_schema.model_validate(result.undo.params))


def test_the_bill_tool_is_one_visible_write_with_a_hidden_undo():
    registry = build_default_registry()

    assert registry.get("finance.set_bill").permission_scope is PermissionScope.write
    assert registry.get("finance.set_bill").hidden is False
    assert registry.get("finance.restore_bill").hidden is True
    # One tool covers create, update and deactivate: no separate delete tool.
    assert [c.name for c in registry.all() if "bill" in c.name and not c.hidden] == [
        "finance.set_bill"
    ]


async def test_creating_a_bill_applies_now_and_undo_removes_it(db, sample_user):
    context = _context(db, sample_user)

    result = await _set(
        context,
        name="Netflix",
        amount=499,
        due_on=date(2026, 11, 3),
        recurrence="monthly",
        payee="Netflix",
    )

    assert result.output["action"] == "created"
    assert "Netflix" in result.output["summary"]
    assert [view.component_id for view in result.views] == ["finance.overview"]
    (bill,) = await service.list_bills(db, sample_user.id)
    assert (bill.amount_minor, bill.recurrence, bill.payee_match_key) == (
        49_900,
        "monthly",
        "netflix",
    )
    assert result.output["bill_id"] == bill.id

    await _undo(context, result)

    assert await service.list_bills(db, sample_user.id, include_inactive=True) == []


async def test_a_new_bill_needs_a_name_amount_and_due_date(db, sample_user):
    with pytest.raises(ValueError, match="amount, due_on"):
        await _set(_context(db, sample_user), name="Netflix")
    assert await service.list_bills(db, sample_user.id, include_inactive=True) == []


async def test_changing_a_bill_by_name_and_undo_puts_every_field_back(db, sample_user):
    context = _context(db, sample_user)
    created = await _set(
        context,
        name="Netflix",
        amount=499,
        due_on=date(2026, 11, 3),
        recurrence="monthly",
        payee="Netflix",
    )

    result = await _set(context, name="netflix", amount=649, payee="")

    assert result.output["action"] == "updated"
    (bill,) = await service.list_bills(db, sample_user.id)
    assert bill.id == created.output["bill_id"]
    assert (bill.amount_minor, bill.payee_match_key) == (64_900, None)

    await _undo(context, result)

    await db.refresh(bill)
    assert (bill.amount_minor, bill.payee_match_key, bill.due_on) == (
        49_900,
        "netflix",
        date(2026, 11, 3),
    )


async def test_stopping_a_bill_deactivates_it_and_undo_reactivates_it(db, sample_user):
    context = _context(db, sample_user)
    created = await _set(
        context, name="Gym", amount=1500, due_on=date(2026, 11, 5), recurrence="monthly"
    )

    result = await _set(context, bill_id=created.output["bill_id"], active=False)

    assert result.output["action"] == "stopped"
    assert await service.list_bills(db, sample_user.id) == []  # Available ignores it
    (bill,) = await service.list_bills(db, sample_user.id, include_inactive=True)
    assert bill.is_active is False

    await _undo(context, result)

    await db.refresh(bill)
    assert bill.is_active is True


async def test_a_card_annual_fee_is_a_yearly_bill_on_the_card(db, sample_user):
    context = _context(db, sample_user)
    card = await service.create_account(
        db, sample_user.id, {"name": "Infinia", "kind": "credit_card", "balance_minor": 0}
    )

    result = await _set(
        context,
        name="Infinia annual fee",
        amount=12500,
        due_on=date(2027, 1, 10),
        recurrence="yearly",
        account_id=card.id,
        payee="HDFC Bank annual fee",
    )

    (bill,) = await service.list_bills(db, sample_user.id)
    assert (bill.recurrence, bill.account_id) == ("yearly", card.id)
    assert "yearly" in result.output["summary"]


async def test_an_unknown_bill_or_a_generic_payee_is_refused(db, sample_user):
    context = _context(db, sample_user)

    with pytest.raises(ValueError, match="not found"):
        await _set(context, bill_id="nope", amount=1)
    with pytest.raises(ValueError, match="too generic"):
        await _set(context, name="Tea", amount=10, due_on=date(2026, 11, 5), payee="12")


async def test_summary_reads_every_bill_with_its_cycle_state(db, sample_user, monkeypatch):
    async def fake_today(db_, user_id):
        return DAY

    monkeypatch.setattr(service, "today", fake_today)
    context = _context(db, sample_user)
    await _set(
        context,
        name="Netflix",
        amount=499,
        due_on=date(2026, 11, 3),
        recurrence="monthly",
        payee="Netflix",
    )
    paused = await _set(context, name="Old gym", amount=900, due_on=date(2026, 11, 8))
    await _set(context, bill_id=paused.output["bill_id"], active=False)
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 10, 28),
            "amount_minor": 49_900,
            "my_share_minor": 49_900,
            "merchant": "Netflix",
        },
    )

    result = await _capability("finance.summary").run(context, SummaryInput())

    rows = {row["name"]: row for row in result.output["tracked_bills"]}
    assert rows["Netflix"]["amount_label"] == "₹499"
    assert rows["Netflix"]["recurrence"] == "monthly"
    # Next due 3 Nov: the cycle runs (3 Oct, 3 Nov], so the 28 Oct payment is its.
    assert rows["Netflix"]["paid_on"] == "2026-10-28"
    assert rows["Old gym"]["paid_on"] is None
    assert rows["Old gym"]["active"] is False
