"""Pydantic wire models for the finance domain.

Amounts are integer **minor units (paise)** on the wire and in storage. The
Assistant capability layer accepts rupees for model ergonomics and converts once
through ``money.rupees_to_minor``; nothing here rounds.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domains.finance.models import (
    BILL_RECURRENCES,
    DEFAULT_CURRENCY,
    FinanceAccount,
    FinanceBill,
    FinanceHead,
    FinanceSettings,
    FinanceTransaction,
)

AccountKind = Literal["bank", "credit_card"]
TransactionDirection = Literal["expense", "refund", "income", "transfer"]
TransactionSource = Literal["manual", "gmail", "phone", "sms", "import"]
TransactionStatus = Literal["posted", "needs_review"]
BillRecurrence = Literal["none", "monthly"]


# --- Accounts -----------------------------------------------------------------


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: AccountKind
    institution: str | None = Field(default=None, max_length=120)
    last4: str | None = Field(default=None, min_length=4, max_length=4)
    balance_minor: int = Field(default=0, ge=0)
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: AccountKind | None = None
    institution: str | None = Field(default=None, max_length=120)
    last4: str | None = Field(default=None, min_length=4, max_length=4)
    balance_minor: int | None = Field(default=None, ge=0)
    is_archived: bool | None = None


class AccountResponse(BaseModel):
    id: str
    name: str
    kind: AccountKind
    institution: str | None = None
    last4: str | None = None
    balance_minor: int
    currency: str
    is_archived: bool
    created_at: datetime
    updated_at: datetime


def serialize_account(account: FinanceAccount) -> AccountResponse:
    return AccountResponse(
        id=account.id,
        name=account.name,
        kind=account.kind,  # type: ignore[arg-type]
        institution=account.institution,
        last4=account.last4,
        balance_minor=account.balance_minor,
        currency=account.currency,
        is_archived=account.is_archived,
        created_at=account.created_at,
        updated_at=account.updated_at,
    )


# --- Heads --------------------------------------------------------------------


class HeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    # None lets the service append after the owner's current last Head; a client
    # that renders the list never has to send 0 and collide with the first.
    sort_order: int | None = None


class HeadUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    sort_order: int | None = None
    is_archived: bool | None = None


class HeadResponse(BaseModel):
    id: str
    name: str
    sort_order: int
    is_archived: bool
    created_at: datetime
    updated_at: datetime


def serialize_head(head: FinanceHead) -> HeadResponse:
    return HeadResponse(
        id=head.id,
        name=head.name,
        sort_order=head.sort_order,
        is_archived=head.is_archived,
        created_at=head.created_at,
        updated_at=head.updated_at,
    )


# --- Transactions -------------------------------------------------------------


class TransactionCreate(BaseModel):
    occurred_on: date | None = None
    amount_minor: int = Field(ge=0, description="Total paid, in paise.")
    my_share_minor: int | None = Field(
        default=None,
        ge=0,
        description="The owner's part, in paise. Defaults to the full amount.",
    )
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)
    direction: TransactionDirection = "expense"
    one_off: bool = False
    head_id: str | None = None
    head: str | None = Field(
        default=None,
        max_length=60,
        description="Head by name; created inline when it does not exist yet.",
    )
    account_id: str | None = None
    merchant: str | None = Field(default=None, max_length=200)
    note: str | None = None
    task_id: str | None = None
    source: TransactionSource = "manual"
    status: TransactionStatus = "posted"
    external_ref: str | None = Field(default=None, max_length=200)


class TransactionUpdate(BaseModel):
    occurred_on: date | None = None
    amount_minor: int | None = Field(default=None, ge=0)
    my_share_minor: int | None = Field(default=None, ge=0)
    direction: TransactionDirection | None = None
    one_off: bool | None = None
    head_id: str | None = None
    head: str | None = Field(default=None, max_length=60)
    account_id: str | None = None
    merchant: str | None = Field(default=None, max_length=200)
    note: str | None = None
    task_id: str | None = None
    status: TransactionStatus | None = None
    external_ref: str | None = Field(default=None, max_length=200)


class TransactionResponse(BaseModel):
    id: str
    occurred_on: date
    amount_minor: int
    my_share_minor: int
    currency: str
    direction: TransactionDirection
    one_off: bool
    head_id: str | None = None
    head_name: str | None = None
    account_id: str | None = None
    account_name: str | None = None
    merchant: str | None = None
    note: str | None = None
    task_id: str | None = None
    source: TransactionSource
    status: TransactionStatus
    created_at: datetime
    updated_at: datetime


def serialize_transaction(
    transaction: FinanceTransaction,
    *,
    head_name: str | None = None,
    account_name: str | None = None,
) -> TransactionResponse:
    return TransactionResponse(
        id=transaction.id,
        occurred_on=transaction.occurred_on,
        amount_minor=transaction.amount_minor,
        my_share_minor=transaction.my_share_minor,
        currency=transaction.currency,
        direction=transaction.direction,  # type: ignore[arg-type]
        one_off=transaction.one_off,
        head_id=transaction.head_id,
        head_name=head_name,
        account_id=transaction.account_id,
        account_name=account_name,
        merchant=transaction.merchant,
        note=transaction.note,
        task_id=transaction.task_id,
        source=transaction.source,  # type: ignore[arg-type]
        status=transaction.status,  # type: ignore[arg-type]
        created_at=transaction.created_at,
        updated_at=transaction.updated_at,
    )


class TransactionListResponse(BaseModel):
    transactions: list[TransactionResponse]
    count: int
    """Rows in this page (``limit``/``offset`` applied)."""
    total_count: int
    """Rows matching the filter across every page."""
    total_minor: int
    """Net spend across the whole filter: Expenses minus refunds; income/transfers 0."""


# --- Bills --------------------------------------------------------------------


class BillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(ge=0)
    due_on: date
    recurrence: BillRecurrence = "none"
    is_active: bool = True
    head_id: str | None = None
    account_id: str | None = None
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)


class BillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    amount_minor: int | None = Field(default=None, ge=0)
    due_on: date | None = None
    recurrence: BillRecurrence | None = None
    is_active: bool | None = None
    head_id: str | None = None
    account_id: str | None = None


class BillResponse(BaseModel):
    id: str
    name: str
    amount_minor: int
    due_on: date
    next_due_on: date
    recurrence: BillRecurrence
    is_active: bool
    head_id: str | None = None
    account_id: str | None = None
    currency: str
    created_at: datetime
    updated_at: datetime


def serialize_bill(bill: FinanceBill, *, today: date, next_due_on: date) -> BillResponse:
    return BillResponse(
        id=bill.id,
        name=bill.name,
        amount_minor=bill.amount_minor,
        due_on=bill.due_on,
        next_due_on=next_due_on,
        recurrence=bill.recurrence,  # type: ignore[arg-type]
        is_active=bill.is_active,
        head_id=bill.head_id,
        account_id=bill.account_id,
        currency=bill.currency,
        created_at=bill.created_at,
        updated_at=bill.updated_at,
    )


# --- Settings -----------------------------------------------------------------


class SettingsUpdate(BaseModel):
    payday_day: int | None = Field(default=None, ge=1, le=31)
    buffer_minor: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class SettingsResponse(BaseModel):
    payday_day: int
    buffer_minor: int
    currency: str
    # Absent until the owner first saves settings; the defaults are still real.
    created_at: datetime | None = None
    updated_at: datetime | None = None


def serialize_settings(settings: FinanceSettings) -> SettingsResponse:
    return SettingsResponse(
        payday_day=settings.payday_day,
        buffer_minor=settings.buffer_minor,
        currency=settings.currency,
        created_at=settings.created_at,
        updated_at=settings.updated_at,
    )


# --- Available -----------------------------------------------------------------


class WindowResponse(BaseModel):
    start: date
    end: date


class OverviewComponents(BaseModel):
    money_on_hand_minor: int
    card_dues_minor: int
    bills_due_minor: int
    planned_task_costs_minor: int
    buffer_minor: int


class MonthSpend(BaseModel):
    month: str
    total_minor: int
    one_off_minor: int


class PlannedTaskResponse(BaseModel):
    task_id: str
    title: str
    planned_minor: int
    due_on: date | None = None
    head_id: str | None = None


class BillDueResponse(BaseModel):
    id: str
    name: str
    amount_minor: int
    due_on: date
    recurrence: BillRecurrence
    is_active: bool


class OverviewResponse(BaseModel):
    available_minor: int
    currency: str
    window: WindowResponse
    components: OverviewComponents
    accounts: list[AccountResponse]
    bills: list[BillDueResponse]
    planned_tasks: list[PlannedTaskResponse]
    month: MonthSpend


# --- Trends -------------------------------------------------------------------


class TrendMonth(BaseModel):
    month: str
    total_minor: int
    one_off_minor: int


class TrendHead(BaseModel):
    head_id: str | None = None
    name: str
    total_minor: int
    # The one-off part of this Head's month, so the All / Regular / One-off
    # filter stays consistent between the monthly series and the by-Head list
    # (#328). Extra on the wire; older payloads default it to zero.
    one_off_minor: int = 0


class TrendsResponse(BaseModel):
    total: list[TrendMonth]
    by_head: list[TrendHead]
    current_month_total_minor: int
    current_month_one_off_minor: int


# --- Task budgets -------------------------------------------------------------


class TaskBudgetPut(BaseModel):
    planned_minor: int | None = Field(default=None, ge=0)
    planned_head_id: str | None = None


class LinkedExpense(BaseModel):
    id: str
    occurred_on: date
    merchant: str | None = None
    my_share_minor: int
    direction: TransactionDirection
    currency: str = DEFAULT_CURRENCY


class TaskBudgetResponse(BaseModel):
    task_id: str
    planned_minor: int | None = None
    actual_minor: int = 0
    variance_minor: int | None = None
    planned_head_id: str | None = None
    currency: str = DEFAULT_CURRENCY
    linked_expenses: list[LinkedExpense] = Field(default_factory=list)


# The table's allowed vocabularies, re-exported so routers/services do not
# hand-copy a second list that can drift from the DB constraints.
__all__ = [
    "BILL_RECURRENCES",
    "DEFAULT_CURRENCY",
    "AccountCreate",
    "AccountResponse",
    "AccountUpdate",
    "BillCreate",
    "BillDueResponse",
    "BillResponse",
    "BillUpdate",
    "HeadCreate",
    "HeadResponse",
    "HeadUpdate",
    "LinkedExpense",
    "MonthSpend",
    "OverviewComponents",
    "OverviewResponse",
    "PlannedTaskResponse",
    "SettingsResponse",
    "SettingsUpdate",
    "TaskBudgetPut",
    "TaskBudgetResponse",
    "TransactionCreate",
    "TransactionListResponse",
    "TransactionResponse",
    "TransactionUpdate",
    "TrendHead",
    "TrendMonth",
    "TrendsResponse",
    "WindowResponse",
    "serialize_account",
    "serialize_bill",
    "serialize_head",
    "serialize_settings",
    "serialize_transaction",
]
