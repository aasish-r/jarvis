"""Money capabilities (#326): the Assistant's surface over the ledger.

These drive the registered Capabilities (the same path the Conversation uses):
reads return the itemised Available View, writes land real rows, and every write's
UndoSpec reverses it. No UI is involved; that is T2's job.
"""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.finance import (
    ListTransactionsInput,
    LogExpenseInput,
    SetTaskCostInput,
    SummaryInput,
    UpdateExpenseInput,
)
from app.domains.finance import service
from app.domains.finance.models import FinanceTransaction
from app.domains.tasks.models import Task

DAY = date(2026, 10, 30)

MONEY_CAPABILITIES = (
    "finance.summary",
    "finance.list_transactions",
    "finance.log_expense",
    "finance.update_expense",
    "finance.set_task_cost",
)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=DAY)


async def _apply_undo(context, result):
    undo = build_default_registry().get(result.undo.capability)
    assert undo is not None
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(context, params)


def test_the_finance_surface_is_registered_with_the_right_scopes():
    registry = build_default_registry()

    for name in MONEY_CAPABILITIES:
        assert registry.get(name) is not None, name
        assert registry.get(name).hidden is False, name

    assert registry.get("finance.summary").permission_scope is PermissionScope.read
    assert registry.get("finance.list_transactions").permission_scope is PermissionScope.read
    for name in (
        "finance.log_expense",
        "finance.update_expense",
        "finance.set_task_cost",
    ):
        assert registry.get(name).permission_scope is PermissionScope.write

    # The undo adapters exist but never reach the model's tool list.
    for name in ("finance.delete_expense", "finance.restore_expense"):
        assert registry.get(name) is not None, name
        assert registry.get(name).hidden is True, name


async def test_summary_returns_the_itemised_available_and_a_valid_view(
    db, sample_user, monkeypatch
):
    context = _context(db, sample_user)
    await service.create_account(
        db, sample_user.id, {"name": "HDFC", "kind": "bank", "balance_minor": 5_000_000}
    )
    await service.create_account(
        db,
        sample_user.id,
        {"name": "Infinia", "kind": "credit_card", "balance_minor": 1_000_000},
    )
    await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 200_000, "occurred_on": DAY, "head": "Dining"},
    )

    async def fake_today(db_, user_id):
        return DAY

    monkeypatch.setattr(service, "today", fake_today)

    result = await _capability("finance.summary").run(context, SummaryInput())

    overview = await service.get_overview(db, sample_user.id, as_of=DAY)
    assert result.output["available_minor"] == overview.available_minor
    assert result.output["window"]["end"] == "2026-11-29"
    assert result.output["components"]["money_on_hand_minor"] == 5_000_000
    # The summary is a read over the same ledger, so it opens both the Available
    # Pane and the spending-trends Pane (#328).
    assert [view.component_id for view in result.views] == [
        "finance.overview",
        "finance.trends",
    ]
    # render() validated the payload against the declared schema; the View
    # Reference carries the same payload for the Pane.
    assert result.views[0].params["available_minor"] == overview.available_minor
    assert len(result.output["trends"]["total"]) == 6
    assert result.output["trends"]["current_month_total_minor"] == 200_000
    assert result.views[1].params["current_month_total_minor"] == 200_000
    assert result.views[1].params["by_head"][0]["name"] == "Dining"


async def test_log_expense_stores_my_share_and_undo_removes_it(db, sample_user):
    context = _context(db, sample_user)

    result = await _capability("finance.log_expense").run(
        context,
        LogExpenseInput(
            amount=6000,
            my_share=2000,
            head="Dining",
            merchant="Toit",
            note="₹4,000 to come back",
        ),
    )

    transaction = await db.get(FinanceTransaction, result.output["expense_id"])
    assert transaction is not None
    assert transaction.amount_minor == 600_000
    assert transaction.my_share_minor == 200_000
    assert transaction.source == "manual"
    assert transaction.status == "posted"
    head = await service.get_head(db, sample_user.id, transaction.head_id)
    assert head is not None and head.name == "Dining"
    assert "available until" in result.output["summary"].lower()
    assert [view.component_id for view in result.views] == ["finance.overview"]

    total, _ = await service.month_spend(db, sample_user.id, DAY)
    assert total == 200_000

    await _apply_undo(context, result)

    stored = await db.get(FinanceTransaction, result.output["expense_id"])
    assert stored.deleted_at is not None
    assert await service.month_spend(db, sample_user.id, DAY) == (0, 0)


async def test_update_expense_is_undoable(db, sample_user):
    context = _context(db, sample_user)
    created = await _capability("finance.log_expense").run(
        context,
        LogExpenseInput(amount=2400, head="Fuel", merchant="HP Petrol", one_off=False),
    )

    updated = await _capability("finance.update_expense").run(
        context,
        UpdateExpenseInput(
            expense_id=created.output["expense_id"],
            my_share=1200,
            merchant="Shell",
            one_off=True,
        ),
    )
    transaction = await db.get(FinanceTransaction, created.output["expense_id"])
    assert transaction.my_share_minor == 120_000
    assert transaction.merchant == "Shell"
    assert transaction.one_off is True

    await _apply_undo(context, updated)

    stored = await db.get(FinanceTransaction, created.output["expense_id"])
    assert stored.my_share_minor == 240_000
    assert stored.merchant == "HP Petrol"
    assert stored.one_off is False


async def test_update_expense_can_clear_optional_fields(db, sample_user):
    context = _context(db, sample_user)
    task = Task(
        user_id=sample_user.id,
        title="Fuel run",
        status="confirmed",
        scheduled_date=date(2026, 11, 2),
    )
    db.add(task)
    await db.flush()
    created = await _capability("finance.log_expense").run(
        context,
        LogExpenseInput(
            amount=2400,
            head="Fuel",
            merchant="HP Petrol",
            note="cash",
            task_id=task.id,
        ),
    )

    await _capability("finance.update_expense").run(
        context,
        UpdateExpenseInput(
            expense_id=created.output["expense_id"],
            task_id=None,
            note=None,
            merchant=None,
        ),
    )

    stored = await db.get(FinanceTransaction, created.output["expense_id"])
    assert stored.task_id is None
    assert stored.note is None
    assert stored.merchant is None


async def test_set_task_cost_reads_actual_and_undo_restores_the_previous_plan(db, sample_user):
    context = _context(db, sample_user)
    task = Task(
        user_id=sample_user.id,
        title="Car servicing",
        status="confirmed",
        scheduled_date=date(2026, 11, 2),
    )
    db.add(task)
    await db.flush()

    result = await _capability("finance.set_task_cost").run(
        context, SetTaskCostInput(task_title="Car servicing", planned_amount=2000)
    )
    assert result.output["planned_minor"] == 200_000
    assert result.output["actual_minor"] == 0

    await service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 10, 26),
            "amount_minor": 300_000,
            "my_share_minor": 300_000,
            "task_id": task.id,
        },
    )
    read = await service.task_budget_response(db, sample_user.id, task.id)
    assert read.actual_minor == 300_000
    assert read.variance_minor == 100_000

    await _apply_undo(context, result)

    cleared = await service.task_budget_response(db, sample_user.id, task.id)
    assert cleared.planned_minor is None


async def test_list_transactions_filters_by_head_one_off_and_text(db, sample_user):
    context = _context(db, sample_user)
    fuel = await service.resolve_head(db, sample_user.id, name="Fuel")
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 10, 3),
            "amount_minor": 240_000,
            "head_id": fuel.id,
            "merchant": "HP Petrol",
        },
    )
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "occurred_on": date(2026, 10, 4),
            "amount_minor": 300_000,
            "merchant": "Car service",
            "one_off": True,
        },
    )

    result = await _capability("finance.list_transactions").run(
        context, ListTransactionsInput(head="Fuel")
    )
    assert result.output["count"] == 1
    assert result.output["transactions"][0]["merchant"] == "HP Petrol"
    assert result.output["total_minor"] == 240_000

    text = await _capability("finance.list_transactions").run(
        context, ListTransactionsInput(query="car service")
    )
    assert text.output["count"] == 1

    one_off = await _capability("finance.list_transactions").run(
        context, ListTransactionsInput(one_off=True)
    )
    assert one_off.output["count"] == 1
    assert one_off.output["transactions"][0]["one_off"] is True


async def test_log_expense_rejects_my_share_above_the_total(db, sample_user):
    context = _context(db, sample_user)

    with pytest.raises(ValueError, match="My share"):
        await _capability("finance.log_expense").run(
            context, LogExpenseInput(amount=100, my_share=200)
        )
