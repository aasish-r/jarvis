"""Pydantic wire models for the finance domain.

Amounts are integer **minor units (paise)** on the wire and in storage. The
Assistant capability layer accepts rupees for model ergonomics and converts once
through ``money.rupees_to_minor``; nothing here rounds.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domains.finance.models import (
    BILL_RECURRENCES,
    DEFAULT_CURRENCY,
    FinanceAccount,
    FinanceBill,
    FinanceHead,
    FinancePayeeRule,
    FinanceSettings,
    FinanceTransaction,
)

AccountKind = Literal["bank", "credit_card", "investment", "wallet", "loan"]
TransactionDirection = Literal["expense", "refund", "income", "transfer", "investment", "family"]
FamilyFlow = Literal["out", "in"]
"""Which way a family row's money went: ``out`` sent, ``in`` received."""
TransactionSource = Literal["manual", "gmail", "phone", "sms", "import"]
TransactionStatus = Literal["posted", "needs_review"]
BillRecurrence = Literal["none", "monthly", "yearly"]
BillRenewalPrompt = Literal["on", "never"]


# --- Accounts -----------------------------------------------------------------


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: AccountKind
    institution: str | None = Field(default=None, max_length=120)
    last4: str | None = Field(default=None, min_length=4, max_length=4)
    balance_minor: int = Field(default=0, ge=0)
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)
    balance_as_of: datetime | None = None


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: AccountKind | None = None
    institution: str | None = Field(default=None, max_length=120)
    last4: str | None = Field(default=None, min_length=4, max_length=4)
    balance_minor: int | None = Field(default=None, ge=0)
    is_archived: bool | None = None
    balance_as_of: datetime | None = None
    # Any owner PATCH confirms a discovered account; ``discovered: false`` is the
    # explicit "yes, this is mine" when nothing else changes.
    discovered: bool | None = None


class AccountResponse(BaseModel):
    id: str
    name: str
    kind: AccountKind
    institution: str | None = None
    last4: str | None = None
    balance_minor: int
    currency: str
    is_archived: bool
    discovered: bool = False
    balance_as_of: datetime | None = None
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
        discovered=bool(account.discovered),
        balance_as_of=account.balance_as_of,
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


class ReviewOption(BaseModel):
    """One one-tap answer to a review question.

    Answering is ``PATCH /transactions/{id}`` with ``patch`` plus
    ``status: "posted"``. ``patch`` carries only the keys it sets (validated
    against ``TransactionUpdate`` on write), so a client can send it verbatim
    without clearing anything by accident.
    """

    label: str = Field(min_length=1, max_length=80)
    patch: dict[str, Any] = Field(default_factory=dict)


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
    flow: FamilyFlow | None = Field(
        default=None,
        description="Family only: out (sent, the default) or in (received).",
    )
    one_off: bool = False
    cashback: bool = Field(default=False, description="Refund only: card cashback.")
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
    title: str | None = Field(default=None, max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=32)
    counterparty: str | None = Field(default=None, max_length=200)
    counter_account_id: str | None = None
    place: str | None = Field(default=None, max_length=120)
    review_question: str | None = Field(default=None, max_length=500)
    review_options: list[ReviewOption] = Field(default_factory=list, max_length=3)


class TransactionUpdate(BaseModel):
    occurred_on: date | None = None
    amount_minor: int | None = Field(default=None, ge=0)
    my_share_minor: int | None = Field(default=None, ge=0)
    direction: TransactionDirection | None = None
    # Family only. Omitted, a row that becomes family keeps the side of the type
    # it had (income/refund → in, else out); any other type clears it.
    flow: FamilyFlow | None = None
    one_off: bool | None = None
    # Only a refund can be cashback; retyping it away clears the flag.
    cashback: bool | None = None
    head_id: str | None = None
    head: str | None = Field(default=None, max_length=60)
    account_id: str | None = None
    merchant: str | None = Field(default=None, max_length=200)
    note: str | None = None
    task_id: str | None = None
    status: TransactionStatus | None = None
    external_ref: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    tags: list[str] | None = Field(default=None, max_length=32)
    counterparty: str | None = Field(default=None, max_length=200)
    counter_account_id: str | None = None
    place: str | None = Field(default=None, max_length=120)
    # Review state is writable so undoing a one-tap answer can restore the
    # question; it never marks the row user_edited.
    review_question: str | None = Field(default=None, max_length=500)
    review_options: list[ReviewOption] | None = Field(default=None, max_length=3)
    # The answer to a per-account question ("Is HDFC Bank ••2210 yours?", #354):
    # ``mine`` confirms the account and posts its waiting rows. An account that is
    # not the owner's is archived from settings instead. Never stored on the row.
    account_answer: Literal["mine"] | None = None
    # The answer to "₹X to Y again on 10 Nov — a separate payment?" (#354):
    # ``same`` removes this row as a repeat (restorable). Never stored on the row.
    duplicate_answer: Literal["same"] | None = None


class RememberedValue(BaseModel):
    """The money value Jarvis kept from an Expense's comment (a ``money`` Memory)."""

    id: str
    text: str


class TransactionResponse(BaseModel):
    id: str
    occurred_on: date
    amount_minor: int
    my_share_minor: int
    currency: str
    direction: TransactionDirection
    flow: FamilyFlow | None = None
    """Set on family rows only: out (sent) or in (received)."""
    one_off: bool
    cashback: bool
    """A refund proven to be card cashback / a reward redemption / a fee reversal;
    it lowers total Spent but belongs to no Head."""
    head_id: str | None = None
    head_name: str | None = None
    account_id: str | None = None
    account_name: str | None = None
    merchant: str | None = None
    note: str | None = None
    task_id: str | None = None
    source: TransactionSource
    status: TransactionStatus
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    counterparty: str | None = None
    counter_account_id: str | None = None
    place: str | None = None
    review_question: str | None = None
    review_options: list[ReviewOption] = Field(default_factory=list)
    user_edited: bool = False
    payee_question: bool = False
    """The row waits on a payee (type) question: an answer teaches the payee by default."""
    evidence_count: int = 0
    remembered: RememberedValue | None = None
    """The value distilled from the Note, with its Memory id so the drawer can forget it."""
    created_at: datetime
    updated_at: datetime


def serialize_transaction(
    transaction: FinanceTransaction,
    *,
    head_name: str | None = None,
    account_name: str | None = None,
    evidence_count: int = 0,
    remembered: RememberedValue | None = None,
) -> TransactionResponse:
    from app.domains.finance.review_queue import payee_group_key  # lazy: it builds on service

    return TransactionResponse(
        id=transaction.id,
        occurred_on=transaction.occurred_on,
        amount_minor=transaction.amount_minor,
        my_share_minor=transaction.my_share_minor,
        currency=transaction.currency,
        direction=transaction.direction,  # type: ignore[arg-type]
        flow=transaction.flow if transaction.direction == "family" else None,  # type: ignore[arg-type]
        one_off=transaction.one_off,
        cashback=transaction.cashback,
        head_id=transaction.head_id,
        head_name=head_name,
        account_id=transaction.account_id,
        account_name=account_name,
        merchant=transaction.merchant,
        note=transaction.note,
        task_id=transaction.task_id,
        source=transaction.source,  # type: ignore[arg-type]
        status=transaction.status,  # type: ignore[arg-type]
        title=transaction.title,
        tags=list(transaction.tags or []),
        counterparty=transaction.counterparty,
        counter_account_id=transaction.counter_account_id,
        place=transaction.place,
        review_question=transaction.review_question,
        review_options=[
            ReviewOption.model_validate(option) for option in transaction.review_options or []
        ],
        user_edited=bool(transaction.user_edited),
        payee_question=transaction.status == "needs_review"
        and payee_group_key(transaction) is not None,
        evidence_count=evidence_count,
        remembered=remembered,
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
    """Net spend across the whole filter: Expenses minus refunds; income, transfers,
    investments and family count 0."""


EvidenceKind = Literal[
    "bank_alert", "card_alert", "merchant_receipt", "investment", "statement", "other"
]


class EvidenceResponse(BaseModel):
    """One source record behind a transaction: the header, never the raw body."""

    id: str
    source: str
    kind: EvidenceKind
    sender: str | None = None
    subject: str | None = None
    received_at: datetime | None = None
    summary: str | None = None
    url: str | None = None
    """Opens this exact email in Gmail; null for non-Gmail sources or without a connection."""


# --- Month cash flow ----------------------------------------------------------


class MonthHead(BaseModel):
    head_id: str | None = None
    name: str
    spent_minor: int


class MonthPlatform(BaseModel):
    platform: str
    amount_minor: int


class MonthTag(BaseModel):
    tag: str
    spent_minor: int
    first_on: date
    last_on: date


class MonthResponse(BaseModel):
    """One local month's cash flow: Spent · Invested · Came in · Moved · Family."""

    month: str
    currency: str
    spent_minor: int
    """Expense My share minus refunds."""
    invested_minor: int
    income_minor: int
    moved_minor: int
    """Transfers between the owner's own accounts."""
    family_sent_minor: int = 0
    """Money sent to family: never Spent."""
    family_received_minor: int = 0
    """Money received from family: never Came in. Kept apart from what was sent
    (not netted) so both are visible."""
    needs_review_count: int
    needs_review_minor: int = 0
    """Total amount of the month's unanswered rows ("₹X waiting on you"); they
    count in no other figure until answered."""
    probably_spending_minor: int = 0
    """The labelled estimate of waiting rows that are most likely real spending
    (#526). Never part of ``spent_minor``."""
    probably_spending_count: int = 0
    by_head: list[MonthHead]
    invested_by_platform: list[MonthPlatform]
    top_tags: list[MonthTag]


# --- Payee rules --------------------------------------------------------------


class PayeeRuleCreate(BaseModel):
    match_key: str = Field(
        min_length=1,
        max_length=200,
        description="A payee name or key; stored through normalize.payee_match_key.",
    )
    label: str | None = Field(default=None, max_length=200)
    head_id: str | None = None
    direction: TransactionDirection | None = None
    tags: list[str] | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, max_length=200)


class PayeeRuleUpdate(BaseModel):
    match_key: str | None = Field(default=None, min_length=1, max_length=200)
    label: str | None = Field(default=None, min_length=1, max_length=200)
    head_id: str | None = None
    direction: TransactionDirection | None = None
    tags: list[str] | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, max_length=200)


class PayeeRuleResponse(BaseModel):
    id: str
    match_key: str
    label: str
    head_id: str | None = None
    direction: TransactionDirection | None = None
    tags: list[str] | None = None
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class ApplyRuleRequest(BaseModel):
    """Optional body of "always for this payee": which corrected fields to teach.

    Omitted means Head, type and tags; the title is only learned when listed.
    """

    fields: list[Literal["head_id", "direction", "tags", "title"]] | None = None


class ApplyRuleResponse(BaseModel):
    rule: PayeeRuleResponse
    applied_count: int
    undo_token: str


def serialize_payee_rule(rule: FinancePayeeRule) -> PayeeRuleResponse:
    return PayeeRuleResponse(
        id=rule.id,
        match_key=rule.match_key,
        label=rule.label,
        head_id=rule.head_id,
        direction=rule.direction,  # type: ignore[arg-type]
        tags=list(rule.tags) if rule.tags is not None else None,
        title=rule.title,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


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
    payee_match_key: str | None = Field(default=None, max_length=200)
    """The payee the paying Expenses carry; normalised on save. Blank means none."""
    benefit_rule: dict | None = None
    """What the Bill gives back: ``{"kind": "percent_off", "rate": 0.1, "payee_match_key": k}``."""
    renewal_prompt: BillRenewalPrompt = "on"
    """``on``: ask "Worth renewing?" before it renews; ``never``: do not (#521)."""


class BillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    amount_minor: int | None = Field(default=None, ge=0)
    due_on: date | None = None
    recurrence: BillRecurrence | None = None
    is_active: bool | None = None
    head_id: str | None = None
    account_id: str | None = None
    payee_match_key: str | None = Field(default=None, max_length=200)
    """Blank clears it."""
    benefit_rule: dict | None = None
    """An empty rule (or null) clears it."""
    renewal_prompt: BillRenewalPrompt | None = None


class BillValue(BaseModel):
    """A Bill's value ledger for its current cycle (#520). Money in paise."""

    paid_minor: int
    saved_minor: int
    earned_minor: int
    got_back_minor: int
    net_minor: int
    last_used_on: date | None = None


class ValueLinkSet(BaseModel):
    bill_id: str
    kind: Literal["saved", "earned"]
    amount_minor: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class ValueLinkResponse(BaseModel):
    id: str
    bill_id: str
    bill_name: str
    transaction_id: str | None = None
    kind: Literal["saved", "earned"]
    amount_minor: int
    occurred_on: date
    note: str | None = None
    derived: bool = False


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
    payee_match_key: str | None = None
    benefit_rule: dict | None = None
    renewal_prompt: BillRenewalPrompt = "on"
    paid_on: date | None = None
    """Date of the latest Expense attached to the current cycle; null when unpaid
    (or the Bill carries no payee key, so nothing can attach)."""
    value: BillValue | None = None
    """Paid, got back, net and last used this cycle; null while the Bill has neither
    paid nor given anything back."""
    created_at: datetime
    updated_at: datetime


def serialize_bill(
    bill: FinanceBill,
    *,
    today: date,
    next_due_on: date,
    paid_on: date | None = None,
    value: BillValue | None = None,
) -> BillResponse:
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
        payee_match_key=bill.payee_match_key,
        benefit_rule=bill.benefit_rule,
        renewal_prompt=bill.renewal_prompt,  # type: ignore[arg-type]
        paid_on=paid_on,
        value=value,
        created_at=bill.created_at,
        updated_at=bill.updated_at,
    )


class SuggestedBill(BaseModel):
    """A payee the detector says charges on a cadence and no Bill tracks yet.

    ``cadence`` is what was seen; ``recurrence`` and ``due_on`` are what a one-tap
    create would use (a likely-yearly single charge becomes a ``yearly`` Bill
    anchored one year after that charge)."""

    payee_match_key: str
    name: str
    cadence: Literal["monthly", "yearly", "likely_yearly"]
    recurrence: BillRecurrence
    amount_minor: int
    due_on: date
    last_charged_on: date
    head_id: str | None = None
    # Set on a card's annual-fee suggestion read from its statement (#528): the Bill
    # is created yearly with this card as its account.
    account_id: str | None = None


# --- Settings -----------------------------------------------------------------


class SettingsUpdate(BaseModel):
    payday_day: int | None = Field(default=None, ge=1, le=31)
    buffer_minor: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    # "" clears the override; the home city is then inferred from spending (#361).
    home_city: str | None = Field(default=None, max_length=120)


CasStatus = Literal["none", "pending", "needs_password", "wrong_password", "unreadable", "ok"]
CasScope = Literal["depository", "rta"]
# The longest CAS password accepted; longer is a 400 that never echoes it.
CAS_PASSWORD_MAX = 128


class CasScopeState(BaseModel):
    """One scope's CAS import as the settings drawer shows it (#359).

    ``password_set`` is all a read ever says about the password; the value is
    write-only. ``status`` is the newest statement's state for this scope and
    ``statement_date`` its valuation date (or the day it arrived).
    """

    password_set: bool = False
    status: CasStatus = "none"
    statement_date: date | None = None


class CasState(BaseModel):
    """Depository (NSDL/CDSL, usually the PAN) and registrar (CAMS/KFintech)."""

    depository: CasScopeState = Field(default_factory=CasScopeState)
    rta: CasScopeState = Field(default_factory=CasScopeState)


class CasPasswordUpdate(BaseModel):
    """Set one scope's CAS PDF password; ``null`` or ``""`` clears it.

    Unbounded here on purpose: the route rejects an over-long value with a 400
    that never echoes it (a validation error would).
    """

    scope: CasScope
    password: str | None = None


class StatementIdentityState(BaseModel):
    """Which parts of the Statement identity are set (#528). Never a value."""

    first_name_set: bool = False
    last_name_set: bool = False
    date_of_birth_set: bool = False
    pan_set: bool = False
    card_last4s_set: bool = False
    mobile_set: bool = False


class StatementQuestion(BaseModel):
    """One quiet Money question: this card's statement is locked and needs its password."""

    account_id: str
    account_name: str
    issuer: str
    status: Literal["needs_password", "wrong_password"]
    statement_date: date | None = None


class StatementState(BaseModel):
    identity: StatementIdentityState = Field(default_factory=StatementIdentityState)
    questions: list[StatementQuestion] = Field(default_factory=list)


class StatementIdentityUpdate(BaseModel):
    """Set parts of the Statement identity; a key sent as ``null`` or ``""`` clears it.

    Every field is ``Any`` on purpose: a validation error would echo the value back,
    so the service validates and a refusal names only the field (HTTP 400).
    """

    first_name: Any = None
    last_name: Any = None
    date_of_birth: Any = None  # ISO ``YYYY-MM-DD``
    pan: Any = None
    card_last4s: Any = None  # a list of four-digit strings
    mobile: Any = None  # the registered mobile (some lenders' PDF password)


class StatementPasswordUpdate(BaseModel):
    """One card's own statement password (the fallback when no pattern opens it).

    ``null`` or ``""`` clears it. ``Any`` for the same reason as the identity.
    """

    account_id: str
    password: Any = None


class SettingsResponse(BaseModel):
    payday_day: int
    buffer_minor: int
    currency: str
    home_city: str | None = None  # the owner's override
    inferred_home_city: str | None = None  # what spending says, shown as the placeholder
    # Absent until the owner first saves settings; the defaults are still real.
    created_at: datetime | None = None
    updated_at: datetime | None = None
    cas: CasState = Field(default_factory=CasState)
    statement: StatementState = Field(default_factory=StatementState)


def serialize_settings(
    settings: FinanceSettings,
    cas: CasState | None = None,
    inferred_home_city: str | None = None,
    statement: StatementState | None = None,
) -> SettingsResponse:
    return SettingsResponse(
        payday_day=settings.payday_day,
        buffer_minor=settings.buffer_minor,
        currency=settings.currency,
        home_city=settings.home_city,
        inferred_home_city=inferred_home_city,
        created_at=settings.created_at,
        updated_at=settings.updated_at,
        cas=cas or CasState(),
        statement=statement or StatementState(),
    )


# --- Holdings (#359) -----------------------------------------------------------

HoldingKind = Literal["equity", "etf", "mutual_fund", "bond", "other"]
CasKind = Literal["nsdl", "cdsl", "cams", "kfintech"]


class HoldingResponse(BaseModel):
    id: str
    name: str
    isin: str
    kind: HoldingKind
    units: str
    """Decimal string as the statement states it ("102.702"); never a float."""
    value_minor: int
    as_of: date
    source_kind: CasKind


class HoldingSource(BaseModel):
    kind: CasKind
    as_of: date


class HoldingsResponse(BaseModel):
    """What the owner holds per the latest CAS of each scope; no live prices."""

    as_of: date | None = None
    total_value_minor: int = 0
    sources: list[HoldingSource] = Field(default_factory=list)
    holdings: list[HoldingResponse] = Field(default_factory=list)


class HoldingKindTotal(BaseModel):
    kind: HoldingKind
    value_minor: int
    count: int


class HoldingsSummary(BaseModel):
    """The Assistant's holdings view: totals by kind and the five largest."""

    as_of: date | None = None
    total_value_minor: int = 0
    count: int = 0
    sources: list[HoldingSource] = Field(default_factory=list)
    by_kind: list[HoldingKindTotal] = Field(default_factory=list)
    top: list[HoldingResponse] = Field(default_factory=list)


# --- Loans (#541) ---------------------------------------------------------------


def is_short(shortfall_minor: int | None, dp_to_loan_percent: str | None) -> bool:
    """True when the lender's report says the pledge no longer covers the loan.

    The report states its own safety, so nothing is computed against an invented
    band: short means a positive shortfall, or a DP-to-loan (decimal string, as the
    report states it) below 100. Unknown or unreadable figures are not short.
    """
    if shortfall_minor is not None and shortfall_minor > 0:
        return True
    if dp_to_loan_percent is None:
        return False
    try:
        return Decimal(dp_to_loan_percent) < 100
    except InvalidOperation:
        return False


class LoanFact(BaseModel):
    """One figure the lender's report states beyond the named columns, grounded in
    the report text (ADR-0057): label and value exactly as the report shows them."""

    label: str
    value: str


class LoanResponse(BaseModel):
    """One loan account and the figures of the lender's newest report.

    ``outstanding_minor`` is the account's balance (the report's outstanding,
    lowered by payments since). Every other figure is the report's own and is
    ``None`` before any report or when the report does not state it; secured and
    revolving figures are ``None`` for a term loan. Interest and charges are
    recorded on the loan, never booked as spending.
    """

    account_id: str
    name: str
    institution: str | None = None
    account_ref: str | None = None
    """The lender's loan account number (``"234760"``)."""
    sanction_minor: int | None = None
    outstanding_minor: int
    outstanding_interest_minor: int | None = None
    outstanding_charges_minor: int | None = None
    drawing_power_minor: int | None = None
    available_for_disbursement_minor: int | None = None
    shortfall_minor: int | None = None
    dp_to_loan_percent: str | None = None
    """Stated coverage percent, a decimal string ("132.40"); never a float."""
    pledged_value_minor: int | None = None
    """The collateral's stated value (pledged securities, gold, property)."""
    lender_name: str | None = None
    """The lender name the report states; ``institution`` is the trusted signer."""
    loan_kind: str | None = None
    """One of ``LOAN_KINDS`` (securities, home, personal, ..., other)."""
    emi_minor: int | None = None
    next_due_on: date | None = None
    interest_rate_percent: str | None = None
    """Decimal string as the report states it ("10.50"); never a float."""
    facts: list[LoanFact] = Field(default_factory=list)
    """Other grounded figures the report states; read by the Assistant."""
    as_of: date | None = None
    """The report's "as on" date; ``None`` before any report."""
    low_coverage: bool = False
    """``is_short(shortfall_minor, dp_to_loan_percent)``."""
    note: str | None = None


class LoansResponse(BaseModel):
    """Every open loan account; never part of Available."""

    loans: list[LoanResponse] = Field(default_factory=list)
    total_outstanding_minor: int = 0


# --- Wallets (#544) --------------------------------------------------------------


class WalletResponse(BaseModel):
    """One live ``wallet`` account (a FASTag, the Amazon Pay balance ...).

    ``balance_minor`` is ``None`` until a balance has been stated (the owner sets it
    once); after that it is the stated balance moved by every later row on the
    wallet (``wallets.py``). ``spent_this_month_minor`` is the net My share spent
    from it in the owner-local month containing today.
    """

    account_id: str
    name: str
    institution: str | None = None
    last4: str | None = None
    balance_minor: int | None = None
    balance_as_of: datetime | None = None
    spent_this_month_minor: int = 0
    discovered: bool = False


class WalletsResponse(BaseModel):
    """Every live wallet; never part of Available or money on hand."""

    wallets: list[WalletResponse] = Field(default_factory=list)
    total_balance_minor: int | None = None
    """Sum of the known balances; ``None`` when no wallet has a balance yet."""
    spent_this_month_minor: int = 0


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
    probably_spending_minor: int = 0
    probably_spending_count: int = 0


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
    # The rest of total_minor (#517): recurring + everyday + one_off == total.
    recurring_minor: int = 0
    everyday_minor: int = 0
    # The labelled estimate of waiting rows (#526); never part of total_minor.
    probably_spending_minor: int = 0
    probably_spending_count: int = 0


class TrendHead(BaseModel):
    head_id: str | None = None
    name: str
    total_minor: int
    # The one-off part of this Head's month, so the All / Regular / One-off
    # filter stays consistent between the monthly series and the by-Head list
    # (#328). Extra on the wire; older payloads default it to zero.
    one_off_minor: int = 0
    # The Recurring part of this Head's current month (#517).
    recurring_minor: int = 0


class TrendsResponse(BaseModel):
    total: list[TrendMonth]
    by_head: list[TrendHead]
    current_month_total_minor: int
    current_month_one_off_minor: int
    current_month_recurring_minor: int = 0
    current_month_everyday_minor: int = 0
    current_month_probably_spending_minor: int = 0
    current_month_probably_spending_count: int = 0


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
    "StatementIdentityState",
    "StatementIdentityUpdate",
    "StatementPasswordUpdate",
    "StatementQuestion",
    "StatementState",
    "SuggestedBill",
    "EvidenceResponse",
    "HeadCreate",
    "HeadResponse",
    "HeadUpdate",
    "LinkedExpense",
    "MonthHead",
    "MonthPlatform",
    "MonthResponse",
    "MonthSpend",
    "MonthTag",
    "OverviewComponents",
    "OverviewResponse",
    "PayeeRuleCreate",
    "PayeeRuleResponse",
    "PayeeRuleUpdate",
    "PlannedTaskResponse",
    "ReviewOption",
    "CasPasswordUpdate",
    "CasScopeState",
    "CasState",
    "HoldingKindTotal",
    "HoldingResponse",
    "HoldingSource",
    "HoldingsResponse",
    "HoldingsSummary",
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
    "serialize_payee_rule",
    "serialize_settings",
    "serialize_transaction",
]
