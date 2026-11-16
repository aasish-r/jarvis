"""Money capabilities (#326): the Assistant's surface over the ledger.

These drive the registered Capabilities (the same path the Conversation uses):
reads return the itemised Available View, writes land real rows, and every write's
UndoSpec reverses it. No UI is involved; that is T2's job.
"""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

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
from app.domains.finance.capture.cas_parser import ParsedHolding
from app.domains.finance.capture.models import FinanceCasStatement, FinanceSourceRecord
from app.domains.finance.holdings import replace_snapshot
from app.domains.finance.models import FinanceTransaction
from app.domains.finance.money import format_inr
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


# --- Review remediation regressions (#326) -----------------------------------


async def test_head_only_update_preserves_my_share_and_undo_restores_the_head(db, sample_user):
    context = _context(db, sample_user)
    created = await _capability("finance.log_expense").run(
        context, LogExpenseInput(amount=6000, my_share=2000, head="Dining")
    )

    updated = await _capability("finance.update_expense").run(
        context,
        UpdateExpenseInput(expense_id=created.output["expense_id"], head="Fuel"),
    )
    transaction = await db.get(FinanceTransaction, created.output["expense_id"])
    assert transaction.amount_minor == 600_000
    assert transaction.my_share_minor == 200_000
    fuel = await service.get_head(db, sample_user.id, transaction.head_id)
    assert fuel is not None and fuel.name == "Fuel"

    await _apply_undo(context, updated)

    stored = await db.get(FinanceTransaction, created.output["expense_id"])
    assert stored.my_share_minor == 200_000
    restored_head = await service.get_head(db, sample_user.id, stored.head_id)
    assert restored_head is not None and restored_head.name == "Dining"


async def test_amount_only_update_and_undo_restore_the_split(db, sample_user):
    context = _context(db, sample_user)
    created = await _capability("finance.log_expense").run(
        context, LogExpenseInput(amount=6000, my_share=2000, head="Dining")
    )

    updated = await _capability("finance.update_expense").run(
        context,
        UpdateExpenseInput(expense_id=created.output["expense_id"], amount=1000),
    )
    transaction = await db.get(FinanceTransaction, created.output["expense_id"])
    assert transaction.amount_minor == 100_000
    assert transaction.my_share_minor == 100_000  # clamped to the new total

    await _apply_undo(context, updated)

    stored = await db.get(FinanceTransaction, created.output["expense_id"])
    assert stored.amount_minor == 600_000
    assert stored.my_share_minor == 200_000


def test_free_string_enums_are_typed_and_fail_validation():
    with pytest.raises(ValidationError):
        ListTransactionsInput(direction="nope")
    with pytest.raises(ValidationError):
        UpdateExpenseInput(expense_id="e1", status="washed")


async def test_list_unknown_head_raises_a_clear_value_error(db, sample_user):
    context = _context(db, sample_user)

    with pytest.raises(ValueError, match="not found"):
        await _capability("finance.list_transactions").run(
            context, ListTransactionsInput(head="No Such Head")
        )


async def test_summary_labels_and_rupee_input_contract(db, sample_user):
    context = _context(db, sample_user)
    await service.create_account(
        db, sample_user.id, {"name": "HDFC", "kind": "bank", "balance_minor": 5_000_000}
    )

    result = await _capability("finance.summary").run(context, SummaryInput())

    assert result.output["available_label"] == format_inr(result.output["available_minor"])
    assert result.output["month_spend_label"] == format_inr(result.output["month"]["total_minor"])
    assert "→" in result.output["window_label"]
    assert result.output["trends"]["total"]  # T3's trends read still rides along

    for model, field in (
        (LogExpenseInput, "amount"),
        (LogExpenseInput, "my_share"),
        (UpdateExpenseInput, "amount"),
        (UpdateExpenseInput, "my_share"),
        (SetTaskCostInput, "planned_amount"),
    ):
        description = model.model_fields[field].description or ""
        assert "rupees" in description.lower(), (model.__name__, field)


async def test_list_transactions_returns_a_filter_wide_total_label(db, sample_user):
    context = _context(db, sample_user)
    for amount in (100, 250):
        await _capability("finance.log_expense").run(context, LogExpenseInput(amount=amount))

    result = await _capability("finance.list_transactions").run(context, ListTransactionsInput())

    assert result.output["total_minor"] == 35_000
    assert result.output["count"] == 2
    assert result.output["total_count"] == 2
    assert result.output["total_label"] == format_inr(35_000)


async def test_set_task_cost_undo_restores_the_planned_head(db, sample_user):
    context = _context(db, sample_user)
    task = Task(
        user_id=sample_user.id,
        title="Car servicing",
        status="confirmed",
        scheduled_date=date(2026, 11, 2),
    )
    db.add(task)
    await db.flush()
    maintenance = await service.create_head(db, sample_user.id, "Maintenance")
    repairs = await service.create_head(db, sample_user.id, "Repairs")

    await _capability("finance.set_task_cost").run(
        context,
        SetTaskCostInput(task_id=task.id, planned_amount=2000, head="Maintenance"),
    )
    second = await _capability("finance.set_task_cost").run(
        context,
        SetTaskCostInput(task_id=task.id, planned_amount=3000, head="Repairs"),
    )
    second_budget = await service.get_task_budget_row(db, sample_user.id, task.id)
    assert second_budget is not None
    assert second_budget.planned_head_id == repairs.id

    await _apply_undo(context, second)

    restored = await service.get_task_budget_row(db, sample_user.id, task.id)
    assert restored is not None
    assert restored.planned_minor == 200_000
    assert restored.planned_head_id == maintenance.id


async def test_first_log_expense_seeds_the_default_heads(db, sample_user):
    from app.core.models import User

    fresh = User(email="cap-fresh@e.com", password_hash="x", name="Fresh")
    db.add(fresh)
    await db.flush()
    context = CapabilityContext(db=db, user_id=fresh.id, today=DAY)

    await _capability("finance.log_expense").run(context, LogExpenseInput(amount=2400))

    heads = await service.list_heads(db, fresh.id, seed=False)
    assert [head.name for head in heads] == list(service.DEFAULT_HEADS)


async def test_summary_as_of_freezes_both_available_and_trends(db, sample_user):
    context = _context(db, sample_user)
    await _capability("finance.log_expense").run(
        context,
        LogExpenseInput(amount=1000, occurred_on=date(2027, 1, 10)),
    )

    result = await _capability("finance.summary").run(
        context, SummaryInput(as_of=date(2027, 1, 15))
    )

    assert result.output["window"]["end"] == "2027-01-29"
    assert result.output["month"]["month"] == "2027-01"
    assert result.output["trends"]["current_month_total_minor"] == 100_000


async def test_update_expense_rejects_explicit_null_amounts(db, sample_user):
    context = _context(db, sample_user)
    created = await _capability("finance.log_expense").run(context, LogExpenseInput(amount=2400))

    for field in ("amount", "my_share"):
        with pytest.raises(ValueError, match="cannot be blank"):
            await _capability("finance.update_expense").run(
                context,
                UpdateExpenseInput(expense_id=created.output["expense_id"], **{field: None}),
            )


# --- Richer ledger (#352) -------------------------------------------------------


async def test_summary_carries_the_month_cash_flow_with_indian_labels(db, sample_user):
    context = _context(db, sample_user)
    for data in (
        {"amount_minor": 12_345_600, "occurred_on": DAY, "head": "Travel"},
        {
            "amount_minor": 2_500_000,
            "occurred_on": DAY,
            "direction": "investment",
            "counterparty": "Zerodha",
        },
        {"amount_minor": 15_000_000, "occurred_on": DAY, "direction": "income"},
        {"amount_minor": 5_000_000, "occurred_on": DAY, "direction": "transfer"},
    ):
        await service.create_transaction(db, sample_user.id, data)

    result = await _capability("finance.summary").run(context, SummaryInput(as_of=DAY))

    flow = result.output["cash_flow"]
    assert flow["month"] == "2026-10"
    assert flow["spent_minor"] == 12_345_600
    assert flow["invested_minor"] == 2_500_000
    assert flow["income_minor"] == 15_000_000
    assert flow["moved_minor"] == 5_000_000
    assert flow["invested_by_platform"] == [{"platform": "Zerodha", "amount_minor": 2_500_000}]
    # Spent is quoted once: month_spend_label is the cash flow's Spent.
    assert "spent_label" not in result.output
    assert result.output["month_spend_label"] == "₹1,23,456"
    assert result.output["invested_label"] == "₹25,000"
    assert result.output["income_label"] == "₹1,50,000"
    assert result.output["moved_label"] == "₹50,000"
    # Spending, trends and the overview's month spend never count the others.
    assert result.output["month"]["total_minor"] == 12_345_600
    assert result.output["trends"]["current_month_total_minor"] == 12_345_600


async def test_list_transactions_returns_titles_tags_and_filters_by_tag_and_type(db, sample_user):
    context = _context(db, sample_user)
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "amount_minor": 80_000,
            "occurred_on": DAY,
            "title": "Fuel at Sri Sita Rama Fuels",
            "tags": ["Car", "Vizag trip"],
            "place": "Visakhapatnam",
            "counterparty": "Sri Sita Rama Fuels",
        },
    )
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "amount_minor": 1_000_000,
            "occurred_on": DAY,
            "direction": "investment",
            "counterparty": "Groww",
        },
    )
    run = _capability("finance.list_transactions").run

    tagged = await run(context, ListTransactionsInput(tag="vizag-trip"))
    assert tagged.output["count"] == 1
    row = tagged.output["transactions"][0]
    assert row["title"] == "Fuel at Sri Sita Rama Fuels"
    assert row["tags"] == ["car", "vizag-trip"]
    assert row["place"] == "Visakhapatnam"
    assert row["counterparty"] == "Sri Sita Rama Fuels"

    invested = await run(context, ListTransactionsInput(direction="investment"))
    assert [row["counterparty"] for row in invested.output["transactions"]] == ["Groww"]
    assert invested.output["total_label"] == "₹0"


async def test_log_expense_accepts_title_tags_and_an_investment(db, sample_user):
    context = _context(db, sample_user)

    result = await _capability("finance.log_expense").run(
        context,
        LogExpenseInput(
            amount=10_000,
            direction="investment",
            merchant="Zerodha",
            title="SIP · Nifty 50 index fund",
            tags=["SIP"],
        ),
    )

    row = await service.get_transaction(db, sample_user.id, result.output["expense_id"])
    assert row.direction == "investment"
    assert row.title == "SIP · Nifty 50 index fund"
    assert row.tags == ["sip"]
    assert row.my_share_minor == row.amount_minor == 1_000_000
    assert "invest" in result.output["summary"].lower()
    flow = await service.month_cash_flow(db, sample_user.id, as_of=DAY)
    assert flow.spent_minor == 0
    assert flow.invested_by_platform[0].platform == "Zerodha"

    await _apply_undo(context, result)
    assert await service.get_transaction(db, sample_user.id, row.id) is None


async def test_update_expense_sets_title_tags_and_type_and_undo_restores(db, sample_user):
    context = _context(db, sample_user)
    logged = await _capability("finance.log_expense").run(
        context, LogExpenseInput(amount=500, my_share=200, title="Coffee", tags=["work"])
    )
    expense_id = logged.output["expense_id"]

    result = await _capability("finance.update_expense").run(
        context,
        UpdateExpenseInput(
            expense_id=expense_id,
            title="Transfer to savings",
            tags=["Savings Move"],
            direction="transfer",
        ),
    )

    row = await service.get_transaction(db, sample_user.id, expense_id)
    assert (row.title, row.tags, row.direction, row.my_share_minor) == (
        "Transfer to savings",
        ["savings-move"],
        "transfer",
        50_000,
    )
    assert row.user_edited is True

    await _apply_undo(context, result)
    await db.refresh(row)
    assert (row.title, row.tags, row.direction, row.my_share_minor) == (
        "Coffee",
        ["work"],
        "expense",
        20_000,
    )


def test_places_are_set_by_capture_not_the_assistant():
    # ADR-0042 addendum #11: `place` was dropped from the write tools to buy
    # headroom; the email pipeline sets it.
    assert "place" not in LogExpenseInput.model_fields
    assert "place" not in UpdateExpenseInput.model_fields


async def test_summary_carries_the_cas_holdings_line(db, sample_user):
    """#359: the Assistant reads the same holdings snapshot the Money page shows."""
    context = _context(db, sample_user)
    empty = await _capability("finance.summary").run(context, SummaryInput(as_of=DAY))
    assert empty.output["holdings_label"] is None
    assert empty.output["holdings"]["top"] == []

    record = FinanceSourceRecord(
        user_id=sample_user.id, source="gmail", external_message_id="cas", parse_state="ignored"
    )
    db.add(record)
    await db.flush()
    statement = FinanceCasStatement(
        user_id=sample_user.id,
        source_record_id=record.id,
        cas_kind="nsdl",
        status="pending",
        as_of=date(2026, 10, 31),
    )
    db.add(statement)
    await db.flush()
    await replace_snapshot(
        db,
        sample_user.id,
        statement,
        [
            ParsedHolding(
                name="INFOSYS LIMITED",
                isin="INE009A01021",
                kind="equity",
                units=Decimal("40"),
                price=Decimal("1612.35"),
                value_minor=6_449_400,
            )
        ],
    )
    result = await _capability("finance.summary").run(context, SummaryInput(as_of=DAY))
    assert result.output["holdings_label"] == "₹64,494 as of 31 Oct 2026"
    assert result.output["holdings"]["total_value_minor"] == 6_449_400
    assert result.output["holdings"]["top"][0]["units"] == "40"
    assert result.output["holdings"]["by_kind"] == [
        {"kind": "equity", "value_minor": 6_449_400, "count": 1}
    ]
    assert "holdings" not in result.output["holdings"]  # a summary, never the whole list
    # Holdings are what is held, never money moved this month.
    assert result.output["cash_flow"]["invested_minor"] == 0
