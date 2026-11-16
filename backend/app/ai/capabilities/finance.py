"""Capabilities over the Money domain.

Thin wrappers over ``app.domains.finance.service``: no ledger logic lives here.
The Assistant can read the itemised Available number, list and search expenses,
log and correct an expense, and set or clear a task's Planned cost. Every write
is undoable through the trust spine, and each mutation re-renders the Available
View so the Conversation answers with the number that just changed.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.domains.finance import holdings, service
from app.domains.finance.money import format_inr, rupees_to_minor
from app.domains.finance.schemas import (
    FamilyFlow,
    HoldingsSummary,
    MonthResponse,
    OverviewResponse,
    TransactionDirection,
    TransactionListResponse,
    TransactionStatus,
    TrendsResponse,
)


async def _overview_payload(
    context: CapabilityContext, as_of: date | None = None
) -> OverviewResponse:
    return await service.get_overview(context.db, context.user_id, as_of=as_of or context.today)


def _money(minor: int) -> str:
    return format_inr(minor)


# --- Available ----------------------------------------------------------------


class SummaryInput(BaseModel):
    as_of: date | None = None


class SummaryOutput(OverviewResponse):
    """The Available overview, plus the spending trends rendered beside it.

    Trends is a read of the same ledger, so it rides on this summary instead of
    a second Capability (ADR-0042/0043 keep the tool surface small) and opens as
    the `finance.trends` Pane from the same call (#328). The formatted labels
    are what the model quotes back: paise and raw integers never reach prose.
    """

    trends: TrendsResponse
    cash_flow: MonthResponse
    """The month's Spent · Invested · Came in · Moved between yours (#352)."""
    available_label: str
    """Indian-grouped Available, e.g. "₹1,29,561" (negative shown honestly)."""
    window_label: str
    """The payday window in prose, e.g. "30 Oct → 29 Nov"."""
    month_spend_label: str
    """Indian-grouped Spent for the current local month (the cash flow's Spent)."""
    invested_label: str
    income_label: str
    moved_label: str
    family_label: str
    """Family money, never Spent or Came in: "₹20,000 sent · ₹5,000 received"."""
    holdings: HoldingsSummary
    """What the owner holds per the last CAS statements (#359): totals by kind and
    the five largest; never priced live."""
    holdings_label: str | None = None
    """E.g. "₹7,27,833.75 as of 31 Oct 2026"; null before any CAS was read."""


@typed_runner(SummaryInput)
async def _run_summary(context: CapabilityContext, params: SummaryInput) -> CapabilityResult:
    day = params.as_of or context.today
    overview = await _overview_payload(context, params.as_of)
    trends = await service.trends(context.db, context.user_id, as_of=day)
    cash_flow = await service.month_cash_flow(context.db, context.user_id, as_of=day)
    snapshot = await holdings.holdings_summary(context.db, context.user_id)
    overview_payload = overview.model_dump(mode="json")
    trends_payload = trends.model_dump(mode="json")
    output = SummaryOutput.model_validate(
        {
            **overview_payload,
            "trends": trends_payload,
            "cash_flow": cash_flow.model_dump(mode="json"),
            "available_label": _money(overview.available_minor),
            "window_label": (f"{overview.window.start:%d %b} → {overview.window.end:%d %b}"),
            "month_spend_label": _money(overview.month.total_minor),
            "invested_label": _money(cash_flow.invested_minor),
            "income_label": _money(cash_flow.income_minor),
            "moved_label": _money(cash_flow.moved_minor),
            "family_label": (
                f"{_money(cash_flow.family_sent_minor)} sent · "
                f"{_money(cash_flow.family_received_minor)} received"
            ),
            "holdings": snapshot.model_dump(mode="json"),
            "holdings_label": (
                f"{_money(snapshot.total_value_minor)} as of {snapshot.as_of:%d %b %Y}"
                if snapshot.as_of
                else None
            ),
        }
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            render("finance.overview", params=overview_payload),
            render("finance.trends", params=trends_payload),
        ],
    )


finance_summary_capability = Capability(
    name="finance.summary",
    description=(
        "Show the amount available before payday (expected salary and money "
        "coming back are not added), this month's spent, invested, income received "
        "and moved, holdings as of the last CAS, and spending by month and Head."
    ),
    input_schema=SummaryInput,
    output_schema=SummaryOutput,
    permission_scope=PermissionScope.read,
    run=_run_summary,
)


# --- List expenses ------------------------------------------------------------


class ListTransactionsInput(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    head: str | None = None
    account_id: str | None = None
    task_id: str | None = None
    one_off: bool | None = None
    direction: TransactionDirection | None = None
    tag: str | None = None
    query: str | None = None
    limit: int = Field(default=25, ge=1, le=100)


class ListTransactionsOutput(TransactionListResponse):
    """The page plus the count/total across the whole filter, with a prose label."""

    total_label: str
    """Indian-grouped net total across the filter, e.g. "₹12,34,567"."""


@typed_runner(ListTransactionsInput)
async def _run_list_transactions(
    context: CapabilityContext, params: ListTransactionsInput
) -> CapabilityResult:
    head_id = None
    if params.head:
        head = await service.resolve_head(
            context.db, context.user_id, name=params.head, create=False
        )
        if head is None:
            raise ValueError(f"Head '{params.head}' was not found.")
        head_id = head.id
    result = await service.transaction_list_response(
        context.db,
        context.user_id,
        date_from=params.date_from,
        date_to=params.date_to,
        head_id=head_id,
        account_id=params.account_id,
        task_id=params.task_id,
        one_off=params.one_off,
        direction=params.direction,
        tag=params.tag,
        query=params.query,
        limit=params.limit,
    )
    payload = result.model_dump(mode="json")
    payload["total_label"] = _money(result.total_minor)
    return CapabilityResult(output=payload)


finance_list_transactions_capability = Capability(
    name="finance.list_transactions",
    description=(
        "List or search expenses by date, Head, tag, type, account, one-off or "
        "text; returns rows and the net total."
    ),
    input_schema=ListTransactionsInput,
    output_schema=ListTransactionsOutput,
    permission_scope=PermissionScope.read,
    run=_run_list_transactions,
)


# --- Log an expense -----------------------------------------------------------

# How the confirmation names a non-expense row; an expense needs no word.
_DIRECTION_COPY = {
    "refund": " refund",
    "income": " income",
    "transfer": " moved between your accounts",
    "investment": " invested",
}
_FAMILY_COPY = {"out": " sent to family", "in": " received from family"}


class LogExpenseInput(BaseModel):
    amount: float = Field(gt=0, description="Total paid, in rupees.")
    my_share: float | None = Field(
        default=None, ge=0, description="Owner's part in rupees; defaults to amount."
    )
    head: str | None = None
    merchant: str | None = None
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    direction: TransactionDirection = "expense"
    flow: FamilyFlow = Field(default="out", description="Family: in if received.")
    note: str | None = None
    occurred_on: date | None = None
    one_off: bool = False
    account_id: str | None = None
    task_id: str | None = None


class LogExpenseOutput(BaseModel):
    expense_id: str
    summary: str
    available_minor: int
    available_label: str
    my_share_minor: int
    amount_minor: int
    window_end: date


@typed_runner(LogExpenseInput)
async def _run_log_expense(context: CapabilityContext, params: LogExpenseInput) -> CapabilityResult:
    data = {
        "amount_minor": rupees_to_minor(params.amount),
        "my_share_minor": (
            rupees_to_minor(params.my_share) if params.my_share is not None else None
        ),
        "occurred_on": params.occurred_on or context.today,
        "head": params.head,
        "merchant": params.merchant,
        "title": params.title,
        "tags": params.tags,
        "note": params.note,
        "one_off": params.one_off,
        "account_id": params.account_id,
        "task_id": params.task_id,
        "direction": params.direction,
        "flow": params.flow,
    }
    transaction = await service.create_transaction(context.db, context.user_id, data)
    overview = await _overview_payload(context)
    where = f" at {params.merchant}" if params.merchant else ""
    head_copy = f" under {params.head}" if params.head else ""
    kind_copy = (
        _FAMILY_COPY.get(transaction.flow or "out", "")
        if params.direction == "family"
        else _DIRECTION_COPY.get(params.direction, "")
    )
    share_copy = (
        f" (my share {_money(transaction.my_share_minor)} of {_money(transaction.amount_minor)})"
        if transaction.my_share_minor != transaction.amount_minor
        else ""
    )
    summary = (
        f"Logged {_money(transaction.amount_minor)}{kind_copy}{where}{head_copy}{share_copy}. "
        f"{_money(overview.available_minor)} available until {overview.window.end:%d %b}."
    )
    output = LogExpenseOutput(
        expense_id=transaction.id,
        summary=summary,
        available_minor=overview.available_minor,
        available_label=_money(overview.available_minor),
        my_share_minor=transaction.my_share_minor,
        amount_minor=transaction.amount_minor,
        window_end=overview.window.end,
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[render("finance.overview", params=overview.model_dump(mode="json"))],
        undo=UndoSpec(capability="finance.delete_expense", params={"expense_id": transaction.id}),
    )


finance_log_expense_capability = Capability(
    name="finance.log_expense",
    description=(
        "Record an expense or investment: total paid plus My share when paying "
        "for others, Head, merchant, title, tags, date, one-off and task "
        "link. Applies immediately; undoable."
    ),
    input_schema=LogExpenseInput,
    output_schema=LogExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_expense,
)


# --- Update an expense --------------------------------------------------------


class UpdateExpenseInput(BaseModel):
    expense_id: str
    amount: float | None = Field(default=None, gt=0, description="New total, in rupees.")
    my_share: float | None = Field(default=None, ge=0, description="New My share, in rupees.")
    head: str | None = None
    merchant: str | None = None
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    direction: TransactionDirection | None = None
    # Not on the model's schema: setting family keeps the row's side, and the
    # undo of a type change sends it back (the tool surface is budgeted).
    flow: SkipJsonSchema[FamilyFlow | None] = None
    note: str | None = None
    occurred_on: date | None = None
    one_off: bool | None = None
    account_id: str | None = None
    task_id: str | None = None
    status: TransactionStatus | None = None


def _rupees(minor: int | None) -> float | None:
    return None if minor is None else minor / 100


class UpdateExpenseOutput(BaseModel):
    expense_id: str
    summary: str


@typed_runner(UpdateExpenseInput)
async def _run_update_expense(
    context: CapabilityContext, params: UpdateExpenseInput
) -> CapabilityResult:
    transaction = await service.get_transaction(context.db, context.user_id, params.expense_id)
    if transaction is None:
        raise ValueError(f"Expense '{params.expense_id}' was not found.")
    data: dict = {}
    for field in (
        "merchant",
        "title",
        "tags",
        "direction",
        "flow",
        "note",
        "occurred_on",
        "one_off",
        "account_id",
        "task_id",
        "status",
    ):
        if field in params.model_fields_set:
            data[field] = getattr(params, field)
    if "head" in params.model_fields_set:
        data["head"] = params.head
    if "amount" in params.model_fields_set:
        data["amount_minor"] = rupees_to_minor(params.amount) if params.amount is not None else None
    if "my_share" in params.model_fields_set:
        data["my_share_minor"] = (
            rupees_to_minor(params.my_share) if params.my_share is not None else None
        )
    undo: dict = {"expense_id": transaction.id}
    if "amount_minor" in data:
        undo["amount"] = _rupees(transaction.amount_minor)
    if "my_share_minor" in data:
        undo["my_share"] = _rupees(transaction.my_share_minor)
    elif "amount_minor" in data or "direction" in data:
        # Lowering the total can clamp My share, and a non-spending type takes
        # the whole amount; restore the split too so undo puts it back exactly.
        undo["my_share"] = _rupees(transaction.my_share_minor)
    for field in ("title", "direction"):
        if field in data:
            undo[field] = getattr(transaction, field)
    if "direction" in data or "flow" in data:
        # A family row's side goes back with its type.
        undo["direction"] = transaction.direction
        undo["flow"] = transaction.flow
    if "tags" in data:
        undo["tags"] = list(transaction.tags or [])
    if "head" in data:
        old_head = (
            await service.get_head(context.db, context.user_id, transaction.head_id)
            if transaction.head_id
            else None
        )
        undo["head"] = old_head.name if old_head is not None else None
    if "merchant" in data:
        undo["merchant"] = transaction.merchant
    if "note" in data:
        undo["note"] = transaction.note
    if "occurred_on" in data:
        undo["occurred_on"] = transaction.occurred_on.isoformat()
    if "one_off" in data:
        undo["one_off"] = transaction.one_off
    if "account_id" in data:
        undo["account_id"] = transaction.account_id
    if "task_id" in data:
        undo["task_id"] = transaction.task_id
    if "status" in data:
        undo["status"] = transaction.status
    updated = await service.update_transaction(context.db, context.user_id, transaction, data)
    overview = await _overview_payload(context)
    output = UpdateExpenseOutput(
        expense_id=updated.id,
        summary=(
            f"Updated the expense. {_money(overview.available_minor)} available "
            f"until {overview.window.end:%d %b}."
        ),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[render("finance.overview", params=overview.model_dump(mode="json"))],
        undo=UndoSpec(capability="finance.update_expense", params=undo),
    )


finance_update_expense_capability = Capability(
    name="finance.update_expense",
    description=(
        "Correct an expense's total, My share, Head, type, title, tags, merchant, "
        "note, date, one-off, account, task link or status. Applies immediately; "
        "undoable."
    ),
    input_schema=UpdateExpenseInput,
    output_schema=UpdateExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_expense,
)


# --- Planned task cost --------------------------------------------------------


class SetTaskCostInput(BaseModel):
    task_id: str | None = None
    task_title: str | None = None
    planned_amount: float | None = Field(
        default=None, ge=0, description="Planned cost in rupees; null clears."
    )
    head: str | None = None


class SetTaskCostOutput(BaseModel):
    task_id: str
    planned_minor: int | None = None
    actual_minor: int
    variance_minor: int | None = None
    summary: str


@typed_runner(SetTaskCostInput)
async def _run_set_task_cost(
    context: CapabilityContext, params: SetTaskCostInput
) -> CapabilityResult:
    task = await service.resolve_task(
        context.db,
        context.user_id,
        task_id=params.task_id,
        task_title=params.task_title,
    )
    prior = await service.get_task_budget_row(context.db, context.user_id, task.id)
    # Snapshot the prior values before the service mutates the same ORM row: a
    # live reference would make the undo describe the state after this write.
    prior_rupees = None if prior is None else prior.planned_minor / 100
    prior_head_name = None
    if prior is not None and prior.planned_head_id:
        prior_head = await service.get_head(context.db, context.user_id, prior.planned_head_id)
        prior_head_name = prior_head.name if prior_head is not None else None
    head = (
        await service.resolve_head(context.db, context.user_id, name=params.head)
        if params.head
        else None
    )
    budget = await service.set_task_budget(
        context.db,
        context.user_id,
        task=task,
        planned_minor=(
            rupees_to_minor(params.planned_amount) if params.planned_amount is not None else None
        ),
        planned_head_id=head.id if head is not None else None,
    )
    if budget.planned_minor is None:
        summary = f"Cleared the Planned cost for '{task.title}'."
    else:
        summary = (
            f"'{task.title}' planned at {_money(budget.planned_minor)}; "
            f"actual {_money(budget.actual_minor)}"
        )
        if budget.variance_minor is not None:
            direction = "over" if budget.variance_minor >= 0 else "under"
            summary += f", {_money(abs(budget.variance_minor))} {direction} plan."
        else:
            summary += "."
    output = SetTaskCostOutput(
        task_id=task.id,
        planned_minor=budget.planned_minor,
        actual_minor=budget.actual_minor,
        variance_minor=budget.variance_minor,
        summary=summary,
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(
            capability="finance.set_task_cost",
            params={
                "task_id": task.id,
                "planned_amount": prior_rupees,
                "head": prior_head_name,
            },
        ),
    )


finance_set_task_cost_capability = Capability(
    name="finance.set_task_cost",
    description=(
        "Set or clear a task's Planned cost and read Actual from linked expenses "
        "at My share. Applies immediately; undoable."
    ),
    input_schema=SetTaskCostInput,
    output_schema=SetTaskCostOutput,
    permission_scope=PermissionScope.write,
    run=_run_set_task_cost,
)


# --- Hidden undo adapters -----------------------------------------------------


class ExpenseIdInput(BaseModel):
    expense_id: str = Field(description="Id of the expense.")


class DeleteExpenseOutput(BaseModel):
    deleted: bool
    expense_id: str


@typed_runner(ExpenseIdInput)
async def _run_delete_expense(
    context: CapabilityContext, params: ExpenseIdInput
) -> CapabilityResult:
    transaction = await service.get_transaction(context.db, context.user_id, params.expense_id)
    if transaction is None:
        raise ValueError(f"Expense '{params.expense_id}' was not found.")
    await service.soft_delete_transaction(context.db, transaction)
    return CapabilityResult(
        output=DeleteExpenseOutput(deleted=True, expense_id=params.expense_id).model_dump()
    )


finance_delete_expense_capability = Capability(
    name="finance.delete_expense",
    description=(
        "Internal: remove a recorded expense. Used only to undo finance.log_expense "
        "and never called directly."
    ),
    input_schema=ExpenseIdInput,
    output_schema=DeleteExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_delete_expense,
    hidden=True,
)


class RestoreExpenseOutput(BaseModel):
    restored: bool
    expense_id: str


@typed_runner(ExpenseIdInput)
async def _run_restore_expense(
    context: CapabilityContext, params: ExpenseIdInput
) -> CapabilityResult:
    transaction = await service.get_transaction(
        context.db, context.user_id, params.expense_id, include_deleted=True
    )
    if transaction is None:
        raise ValueError(f"Expense '{params.expense_id}' was not found.")
    await service.restore_transaction(context.db, transaction)
    return CapabilityResult(
        output=RestoreExpenseOutput(restored=True, expense_id=params.expense_id).model_dump()
    )


finance_restore_expense_capability = Capability(
    name="finance.restore_expense",
    description=(
        "Internal: restore a removed expense. Used only to undo an expense delete "
        "and never called directly."
    ),
    input_schema=ExpenseIdInput,
    output_schema=RestoreExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_expense,
    hidden=True,
)


__all__ = [
    "ExpenseIdInput",
    "ListTransactionsInput",
    "LogExpenseInput",
    "SetTaskCostInput",
    "SummaryInput",
    "UpdateExpenseInput",
    "finance_delete_expense_capability",
    "finance_list_transactions_capability",
    "finance_log_expense_capability",
    "finance_restore_expense_capability",
    "finance_set_task_cost_capability",
    "finance_summary_capability",
    "finance_update_expense_capability",
]
