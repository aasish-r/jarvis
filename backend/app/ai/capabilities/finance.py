"""Capabilities over the Money domain.

Thin wrappers over ``app.domains.finance.service``: no ledger logic lives here.
The Assistant can read the itemised Available number, list and search expenses,
log and correct an expense, and set or clear a task's Planned cost. Every write
is undoable through the trust spine, and each mutation re-renders the Available
View so the Conversation answers with the number that just changed.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.domains.finance import holdings, review_queue, service
from app.domains.finance.models import FinanceTransaction
from app.domains.finance.money import format_inr, rupees_to_minor
from app.domains.finance.schemas import (
    HoldingsSummary,
    MonthResponse,
    OverviewResponse,
    TransactionDirection,
    TransactionListResponse,
    TransactionStatus,
    TransactionUpdate,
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
        "coming back not added), this month's spent, invested, income received "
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
        "text, with the net total."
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
    }
    transaction = await service.create_transaction(context.db, context.user_id, data)
    overview = await _overview_payload(context)
    where = f" at {params.merchant}" if params.merchant else ""
    head_copy = f" under {params.head}" if params.head else ""
    kind_copy = _DIRECTION_COPY.get(params.direction, "")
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
        "Record an expense or investment: total paid, My share when paying for "
        "others, Head, merchant, title, tags, date, one-off, task link. Applies "
        "immediately; undoable."
    ),
    input_schema=LogExpenseInput,
    output_schema=LogExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_expense,
)


# --- Money questions: the review Pane and its answers -------------------------
#
# A row the code could not settle asks the owner a question. The bell carries a
# few of them (``finance_review``); opening one — or a "Needs a look" row on
# Money — seeds a Conversation whose Pane is ``finance.review``: the payment,
# its evidence and the answers to tap. The owner taps an answer (the Pane's
# ``answer`` action) or says it in words, and both land on the same
# ``service.update_transaction`` the Money screen's PATCH uses, so payee rules,
# ``user_edited``, totals and the bell's own resolution behave identically.

FINANCE_REVIEW_COMPONENT_ID = "finance.review"

# The row fields a review answer (or its undo) can touch: everything the Money
# PATCH can, so an undo puts the row back exactly whichever way it was answered.
_REVIEW_SNAPSHOT_FIELDS = (
    "occurred_on",
    "amount_minor",
    "my_share_minor",
    "direction",
    "one_off",
    "head_id",
    "account_id",
    "merchant",
    "note",
    "task_id",
    "status",
    "title",
    "tags",
    "counterparty",
    "counter_account_id",
    "place",
)


async def _account_payload(db: AsyncSession, user_id: str, account_id: str | None):
    if not account_id:
        return None
    account = await service.get_account(db, user_id, account_id)
    if account is None:
        return None
    return {
        "id": account.id,
        "name": account.name,
        "institution": account.institution,
        "last4": account.last4,
        "kind": account.kind,
        "discovered": bool(account.discovered),
        "is_archived": bool(account.is_archived),
    }


async def finance_review_view(db: AsyncSession, user_id: str, transaction_id: str) -> ViewReference:
    """The ``finance.review`` Pane for one row, rendered from the live ledger.

    The one builder shared by the seed routes and every answer, so the payload
    cannot drift between "open it" and "answer it". A row that no longer waits
    renders its settled state (``answered``) with no answers to tap.
    """
    row = await service.get_transaction(db, user_id, transaction_id, include_deleted=True)
    if row is None:
        raise LookupError(f"Transaction '{transaction_id}' was not found.")
    (serialized,) = await service.serialize_transactions(db, user_id, [row])
    evidence = await service.transaction_evidence(db, user_id, row)
    question = (
        await review_queue.question_for_transaction(db, user_id, row.id)
        if row.deleted_at is None
        else None
    )
    open_count = len(await review_queue.open_questions(db, user_id))
    params: dict[str, Any] = {
        "transaction": serialized.model_dump(mode="json"),
        "account": await _account_payload(db, user_id, row.account_id),
        "question": row.review_question,
        "options": list(row.review_options or []) if question is not None else [],
        "ref": {"type": question.kind, "id": question.ref_id} if question else None,
        "asks_account": bool(question and question.kind == "account"),
        "waiting_count": question.waiting_count if question else 0,
        "evidence": [item.model_dump(mode="json") for item in evidence],
        "answered": question is None,
        "removed": row.deleted_at is not None,
        "open_count": open_count,
    }
    return render(FINANCE_REVIEW_COMPONENT_ID, params=params)


# The seed routes' reads, kept here so the Conversation router reaches the
# ledger through the capability layer (as it does for the planner and the
# suggestion review) rather than importing the finance domain.


async def open_question_by_ref(
    db: AsyncSession, user_id: str, ref_type: str, ref_id: str
) -> tuple[str, dict] | None:
    """A bell item's question, if still open: the row to show and its ``ref``."""
    for question in await review_queue.open_questions(db, user_id):
        if question.key == (ref_type, ref_id):
            return question.transaction_id, {"type": question.kind, "id": question.ref_id}
    return None


async def open_question_for_row(db: AsyncSession, user_id: str, transaction_id: str) -> dict | None:
    """The ``ref`` of the question a Money row waits on; ``LookupError`` if no such row."""
    if await service.get_transaction(db, user_id, transaction_id) is None:
        raise LookupError(f"Transaction '{transaction_id}' was not found.")
    question = await review_queue.question_for_transaction(db, user_id, transaction_id)
    return {"type": question.kind, "id": question.ref_id} if question else None


async def resync_money_bell(db: AsyncSession, user_id: str) -> None:
    from app.domains.finance.review_bell import sync_review_bell

    await sync_review_bell(db, user_id)


def money_review_copy(view: dict) -> str:
    """The seed turn: quote the question, name the payment, say how to answer."""
    params = view.get("params") or {}
    row = params.get("transaction") or {}
    question = params.get("question") or "This payment needs a look."
    amount = _money(int(row.get("amount_minor") or 0))
    day = date.fromisoformat(str(row["occurred_on"])).strftime("%d %b").lstrip("0")
    payee = row.get("counterparty") or row.get("merchant") or row.get("title")
    where = f" at {payee}" if payee else ""
    if params.get("asks_account"):
        count = int(params.get("waiting_count") or 1)
        noun = "payment waits" if count == 1 else "payments wait"
        return (
            f"“{question}” {count} {noun} on this — the newest is {amount} on {day}{where}. "
            "Tap Yes, mine or Not mine on the right, or just tell me."
        )
    return (
        f"“{question}” ({amount} on {day}{where}.) Tap an answer on the right, or tell me in "
        "your own words — for example “that's fuel at HP, put it under Travel” or "
        "“this was my mom”."
    )


async def _focused_review_row(
    db: AsyncSession, user_id: str, transaction_id: str | None
) -> FinanceTransaction:
    """The row a Money answer is about: an explicit id, else the open Pane's row.

    The model sees prose only, so "this one" is resolved server-side from the
    active Panel Set (the same rule the suggestion review uses).
    """
    if transaction_id is None:
        from app.domains.conversation import service as conversation_service

        found = await conversation_service.find_active_view_reference(
            db, user_id, component_id=FINANCE_REVIEW_COMPONENT_ID
        )
        params = (found[1].get("params") or {}) if found is not None else {}
        transaction_id = (params.get("transaction") or {}).get("id")
        if not isinstance(transaction_id, str) or not transaction_id:
            raise ValueError(
                "No Money question is open. Ask which payment they mean, or list the "
                "rows that need a look."
            )
    row = await service.get_transaction(db, user_id, transaction_id)
    if row is None:
        raise ValueError(f"Transaction '{transaction_id}' was not found.")
    return row


class NextQuestion(BaseModel):
    """The next open Money question, so a reply can offer it after an answer."""

    transaction_id: str
    question: str | None = None
    amount_label: str
    occurred_on: date
    waiting_count: int = 1


async def _next_question(db: AsyncSession, user_id: str) -> tuple[NextQuestion | None, int]:
    questions = await review_queue.open_questions(db, user_id)
    if not questions:
        return None, 0
    first = questions[0]
    upcoming = NextQuestion(
        transaction_id=first.transaction_id,
        question=first.question,
        amount_label=_money(first.amount_minor),
        occurred_on=first.occurred_on,
        waiting_count=first.waiting_count,
    )
    return upcoming, len(questions)


async def _review_followup(
    db: AsyncSession, user_id: str, answered_id: str
) -> tuple[list[ViewReference], NextQuestion | None, int]:
    """After an answer: the next question's Pane, or this row settled when none is left.

    A row that still waits (an edit that did not post it) keeps its own Pane.
    """
    upcoming, open_count = await _next_question(db, user_id)
    if await review_queue.question_for_transaction(db, user_id, answered_id) is not None:
        target = answered_id
    else:
        target = upcoming.transaction_id if upcoming is not None else answered_id
    return [await finance_review_view(db, user_id, target)], upcoming, open_count


def _row_snapshot(row: FinanceTransaction) -> dict[str, Any]:
    snapshot: dict[str, Any] = {"id": row.id, "deleted": row.deleted_at is not None}
    for field in _REVIEW_SNAPSHOT_FIELDS:
        value = getattr(row, field)
        if field == "occurred_on":
            value = value.isoformat()
        elif field == "tags":
            value = list(value or [])
        snapshot[field] = value
    return snapshot


async def _review_undo(
    db: AsyncSession, user_id: str, row: FinanceTransaction, *, settles_account: bool
) -> UndoSpec:
    """Snapshot every row (and the account) an answer is about to change."""
    rows = [row]
    account_snapshot = None
    if settles_account and row.account_id:
        account = await service.get_account(db, user_id, row.account_id)
        if account is not None:
            waiting = await service.rows_waiting_on_account(db, user_id, account)
            rows = [row, *[other for other in waiting if other.id != row.id]]
            account_snapshot = {
                "id": account.id,
                "discovered": bool(account.discovered),
                "is_archived": bool(account.is_archived),
            }
    return UndoSpec(
        capability="finance.restore_review",
        params={"rows": [_row_snapshot(item) for item in rows], "account": account_snapshot},
    )


# What the model may say for an account question's two answers.
_ACCOUNT_ANSWER_ALIASES = {"mine": "mine", "yes": "mine", "not_mine": "not_mine", "no": "not_mine"}


def _option_patch(row: FinanceTransaction, label: str) -> dict:
    """The stored patch of the answer named ``label`` (labels compare loosely)."""
    options = list(row.review_options or [])
    wanted = " ".join(label.split()).casefold()
    for option in options:
        if " ".join(str(option.get("label") or "").split()).casefold() == wanted:
            return dict(option.get("patch") or {})
    alias = _ACCOUNT_ANSWER_ALIASES.get(wanted.replace(" ", "_"))
    for option in options:
        if alias is not None and (option.get("patch") or {}).get("account_answer") == alias:
            return dict(option["patch"])
    labels = ", ".join(f"“{option.get('label')}”" for option in options) or "none"
    raise ValueError(
        f"“{label}” is not one of this question's answers ({labels}). To say what it is "
        "in other words, set the title, Head, tags, type or payee on the expense instead."
    )


class ReviewRowSnapshot(BaseModel):
    id: str
    deleted: bool = False
    occurred_on: date
    amount_minor: int
    my_share_minor: int
    direction: str
    one_off: bool = False
    head_id: str | None = None
    account_id: str | None = None
    merchant: str | None = None
    note: str | None = None
    task_id: str | None = None
    status: str
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    counterparty: str | None = None
    counter_account_id: str | None = None
    place: str | None = None


class ReviewAccountSnapshot(BaseModel):
    id: str
    discovered: bool
    is_archived: bool


class RestoreReviewInput(BaseModel):
    rows: list[ReviewRowSnapshot]
    account: ReviewAccountSnapshot | None = None


class RestoreReviewOutput(BaseModel):
    restored: int


@typed_runner(RestoreReviewInput)
async def _run_restore_review(
    context: CapabilityContext, params: RestoreReviewInput
) -> CapabilityResult:
    """Put the rows and the account back; a field already at its old value is left alone."""
    db, user_id = context.db, context.user_id
    if params.account is not None:
        account = await service.get_account(db, user_id, params.account.id)
        if account is not None:
            await service.update_account(
                db,
                user_id,
                account,
                {
                    "discovered": params.account.discovered,
                    "is_archived": params.account.is_archived,
                },
                owner_edit=False,
            )
    restored = 0
    for snap in params.rows:
        row = await service.get_transaction(db, user_id, snap.id, include_deleted=True)
        if row is None:
            continue
        if row.deleted_at is not None and not snap.deleted:
            row = await service.restore_transaction(db, row)
        data: dict[str, Any] = {}
        for field in _REVIEW_SNAPSHOT_FIELDS:
            wanted = getattr(snap, field)
            current = getattr(row, field)
            current = list(current or []) if field == "tags" else current
            if current != wanted:
                data[field] = wanted
        if {"amount_minor", "my_share_minor", "direction"} & set(data):
            data["amount_minor"] = snap.amount_minor
            data["my_share_minor"] = snap.my_share_minor
        if data:
            await service.update_transaction(db, user_id, row, data, owner_edit=False)
        restored += 1
    return CapabilityResult(output=RestoreReviewOutput(restored=restored).model_dump())


finance_restore_review_capability = Capability(
    name="finance.restore_review",
    description=(
        "Internal: put Money rows (and an account) back as they were before a "
        "question was answered. Used only to undo an answer and never called directly."
    ),
    input_schema=RestoreReviewInput,
    output_schema=RestoreReviewOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_review,
    hidden=True,
)


# --- Update an expense --------------------------------------------------------


class UpdateExpenseInput(BaseModel):
    # Omitted: the row of the Money question open in the side panel.
    expense_id: str | None = None
    answer: str | None = Field(default=None, description="An answer label from its question.")
    amount: float | None = Field(default=None, gt=0, description="New total, in rupees.")
    my_share: float | None = Field(default=None, ge=0, description="New My share, in rupees.")
    head: str | None = None
    merchant: str | None = None
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    direction: TransactionDirection | None = None
    counterparty: str | None = None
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
    open_count: int | None = None
    """Money questions still open, when this edit was on a row that needed a look."""
    next_question: NextQuestion | None = None


def _summarize_update(params: UpdateExpenseInput) -> str:
    answer = " ".join((params.answer or "").split()).casefold()
    if not answer:
        return "Updated the expense"
    if answer in {"yes, mine", "mine"}:
        return "Confirmed the account is yours"
    if answer in {"not mine", "not_mine"}:
        return "Removed the account and its payments"
    return f"Answered “{params.answer}”"


@typed_runner(UpdateExpenseInput)
async def _run_update_expense(
    context: CapabilityContext, params: UpdateExpenseInput
) -> CapabilityResult:
    if params.expense_id is None:
        transaction = await _focused_review_row(context.db, context.user_id, None)
    else:
        transaction = await service.get_transaction(context.db, context.user_id, params.expense_id)
        if transaction is None:
            raise ValueError(f"Expense '{params.expense_id}' was not found.")
    question = await review_queue.question_for_transaction(
        context.db, context.user_id, transaction.id
    )
    was_waiting = transaction.status == "needs_review"
    data: dict = {}
    if params.answer is not None:
        if question is None:
            raise ValueError("That payment no longer needs a look.")
        # Exactly the Money screen's one-tap answer: the option's patch plus
        # posted, validated as the same PATCH body.
        data = TransactionUpdate.model_validate(
            {**_option_patch(transaction, params.answer), "status": "posted"}
        ).model_dump(exclude_unset=True)
    for field in (
        "merchant",
        "title",
        "tags",
        "direction",
        "counterparty",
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
    if was_waiting:
        # An edit on a row that needs a look answers it (an option, or the
        # owner's own words with status posted): snapshot the row whole — and,
        # when it settles an account question, every row waiting on that
        # account and the account — so undo restores the question too.
        settles_account = (
            question is not None
            and question.kind == "account"
            and ("account_answer" in data or data.get("status") == "posted")
        )
        undo_spec = await _review_undo(
            context.db, context.user_id, transaction, settles_account=settles_account
        )
    else:
        undo_spec = await _update_undo(context, transaction, data)
    updated = await service.update_transaction(context.db, context.user_id, transaction, data)
    if was_waiting:
        views, upcoming, open_count = await _review_followup(
            context.db, context.user_id, updated.id
        )
        still_waiting = (
            await review_queue.question_for_transaction(context.db, context.user_id, updated.id)
            is not None
        )
        summary = (
            "Updated; it still needs a look (post it to answer)."
            if still_waiting
            else f"{_summarize_update(params)}; it no longer needs a look."
        )
        if upcoming is not None and upcoming.transaction_id != updated.id:
            summary += f" Next: {upcoming.question or upcoming.amount_label + ' needs a look'}"
        output = UpdateExpenseOutput(
            expense_id=updated.id,
            summary=summary,
            open_count=open_count,
            next_question=upcoming,
        )
        return CapabilityResult(output=output.model_dump(mode="json"), views=views, undo=undo_spec)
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
        undo=undo_spec,
    )


async def _update_undo(
    context: CapabilityContext, transaction: FinanceTransaction, data: dict
) -> UndoSpec:
    """The prior value of every field this correction touches (a posted row)."""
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
    if "tags" in data:
        undo["tags"] = list(transaction.tags or [])
    if "head" in data:
        old_head = (
            await service.get_head(context.db, context.user_id, transaction.head_id)
            if transaction.head_id
            else None
        )
        undo["head"] = old_head.name if old_head is not None else None
    if "occurred_on" in data:
        undo["occurred_on"] = transaction.occurred_on.isoformat()
    for field in ("merchant", "counterparty", "note", "one_off", "account_id", "task_id", "status"):
        if field in data:
            undo[field] = getattr(transaction, field)
    return UndoSpec(capability="finance.update_expense", params=undo)


finance_update_expense_capability = Capability(
    name="finance.update_expense",
    description=(
        "Fix an expense or answer one that needs a look (answer=, or fields + "
        "status 'posted'; no id: the open one). Applies immediately; undoable."
    ),
    input_schema=UpdateExpenseInput,
    output_schema=UpdateExpenseOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_expense,
    summarize=_summarize_update,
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
    "FINANCE_REVIEW_COMPONENT_ID",
    "ExpenseIdInput",
    "RestoreReviewInput",
    "ListTransactionsInput",
    "LogExpenseInput",
    "SetTaskCostInput",
    "SummaryInput",
    "UpdateExpenseInput",
    "finance_delete_expense_capability",
    "finance_restore_review_capability",
    "finance_review_view",
    "finance_list_transactions_capability",
    "finance_log_expense_capability",
    "finance_restore_expense_capability",
    "finance_set_task_cost_capability",
    "finance_summary_capability",
    "finance_update_expense_capability",
]
