"""Money is the owner's ledger: accounts, Heads, Expenses, Bills and plans.

One primitive carries the domain: a **FinanceTransaction** (an Expense in the
product language) stores the total paid and the owner's **My share**. Only My
share feeds spending, trends and task Actual cost; the rest of a shared payment
is a plain note, never a receivable. Amounts are integer minor units (paise) so
no rounding ever enters the ledger.

Task money is finance-owned too: a **FinanceTaskBudget** is keyed by a detached
task id with deliberately **no foreign key**, so the tasks domain's 30-day purge
can never cascade finance history away, and the tasks domain gains no money
columns (ADR-0054).
"""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

DEFAULT_CURRENCY = "INR"
DEFAULT_PAYDAY_DAY = 29
DEFAULT_BUFFER_MINOR = 1_000_000  # ₹10,000

ACCOUNT_KINDS = ("bank", "credit_card", "investment", "wallet", "loan")
TRANSACTION_DIRECTIONS = ("expense", "refund", "income", "transfer", "investment", "family")
# Spending, trends, month spend and a task's Actual cost count only these two
# (refunds subtract); transfers, investments, income and family never count.
SPENDING_DIRECTIONS = ("expense", "refund")
# Money sent to or received from family: never Spent, never Came in. It is the
# one type that does not say which way the money went, so a family row also
# stores its ``flow`` (``out`` sent, ``in`` received); every other row leaves
# ``flow`` NULL because its type already says it.
FAMILY = "family"
FAMILY_FLOWS = ("out", "in")
MAX_TAGS = 8
MAX_TAG_LENGTH = 40
TRANSACTION_SOURCES = ("manual", "gmail", "phone", "sms", "import")
TRANSACTION_STATUSES = ("posted", "needs_review")
HOLDING_KINDS = ("equity", "etf", "mutual_fund", "bond", "other")
BILL_RECURRENCES = ("none", "monthly", "yearly")
BILL_RENEWAL_PROMPTS = ("on", "never")

# The Heads a fresh owner starts with; seeding is lazy on first read, so an
# owner who never opens Money pays no write (the recurring-occurrence precedent).
DEFAULT_HEADS = (
    "Fuel",
    "Groceries",
    "Dining",
    "Travel",
    "Shopping",
    "Bills",
    "Rent",
    "Subscriptions",
    "Car",
    "Health",
    "Entertainment",
    "Home",
    "Gifts",
    "Education",
    "Personal care",
)


class FinanceAccount(OwnedBase, TimestampMixin):
    """A bank account (money on hand), a credit card (outstanding dues) or an
    investment platform (where Invested money goes), a FASTag ``wallet`` or a
    ``loan`` owed to a lender.

    For a ``bank`` row ``balance_minor`` is money the owner has. For a
    ``credit_card`` row it is the amount owed, so both kinds are positive
    numbers in their own direction. A card's balance is never part of Available:
    Available subtracts the card's *bills* (``card_bills.py``, #558). An
    ``investment`` row is never part of Available, nor is a ``wallet`` (a FASTag,
    identified by the vehicle's last four digits, #354). For a ``loan`` row (#541,
    a loan against securities) ``balance_minor`` is the outstanding owed: the
    lender's newest valuation report sets it, a payment to the lender (Moved,
    bank -> loan) lowers it, and it is never part of Available. ``discovered`` marks a row
    Jarvis created from evidence until the owner confirms it (any owner PATCH);
    ``balance_as_of`` is when the balance was last stated.
    """

    __tablename__ = "finance_accounts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('bank', 'credit_card', 'investment', 'wallet', 'loan')",
            name="ck_finance_accounts_kind",
        ),
        Index("ix_finance_accounts_user_kind", "user_id", "kind"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    balance_minor: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    discovered: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    balance_as_of: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When the owner archived it: the captured rows it took out of the totals carry
    # this ``deleted_at``, so restoring the account brings exactly those back.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Card statements (#528): the id of the password pattern that last opened this
    # card's statement PDF (``statement_patterns``), and, when no pattern does, the
    # owner's own password for it, Fernet-encrypted. Neither is ever returned by a read.
    statement_pattern_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    statement_password_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class FinanceHead(OwnedBase, TimestampMixin):
    """An owner-defined spending Head (the product's word for a category)."""

    __tablename__ = "finance_heads"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_finance_heads_user_name"),
        Index("ix_finance_heads_user_sort", "user_id", "sort_order"),
    )

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )


class FinanceTransaction(OwnedBase, TimestampMixin):
    """One recorded payment, refund, income, transfer, investment or family move.

    ``amount_minor`` is the **total paid**; ``my_share_minor`` is the owner's
    part and defaults to the full amount. Spending reads count only My share.
    ``title`` is the human line the feed shows; ``tags`` is a short normalised
    list that cuts across Heads; ``counter_account_id`` is the other own account
    of a transfer. ``user_edited`` is set by any owner edit and blocks every
    automated overwrite (receipt enrichment, rule re-apply, re-import).
    ``task_id`` is a detached string reference (no FK, see ADR-0054) so a task
    purge never deletes the owner's financial history.
    """

    __tablename__ = "finance_transactions"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('expense', 'refund', 'income', 'transfer', 'investment', 'family')",
            name="ck_finance_transactions_direction",
        ),
        # A family row always says which way it went; no other row has a side.
        CheckConstraint(
            "(direction = 'family' AND flow IS NOT NULL AND flow IN ('out', 'in')) "
            "OR (direction != 'family' AND flow IS NULL)",
            name="ck_finance_transactions_flow",
        ),
        CheckConstraint(
            "source IN ('manual', 'gmail', 'phone', 'sms', 'import')",
            name="ck_finance_transactions_source",
        ),
        CheckConstraint(
            "status IN ('posted', 'needs_review')",
            name="ck_finance_transactions_status",
        ),
        CheckConstraint(
            "amount_minor >= 0 AND my_share_minor >= 0 AND my_share_minor <= amount_minor",
            name="ck_finance_transactions_amounts",
        ),
        Index("ix_finance_transactions_user_date", "user_id", "occurred_on"),
        Index("ix_finance_transactions_user_head", "user_id", "head_id"),
        Index("ix_finance_transactions_user_account", "user_id", "account_id"),
        Index("ix_finance_transactions_user_task", "user_id", "task_id"),
        # One external message can become at most one canonical row. Capture
        # writes set this; manual entries leave it NULL (SQLite ignores NULLs
        # in a partial unique index, so many manual rows are fine).
        Index(
            "uq_finance_transactions_user_source_ref",
            "user_id",
            "source",
            "external_ref",
            unique=True,
            sqlite_where=text("external_ref IS NOT NULL"),
        ),
    )

    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    my_share_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY
    )
    direction: Mapped[str] = mapped_column(
        String(20), nullable=False, default="expense", server_default="expense"
    )
    one_off: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    # A card credit proven to be cashback / a reward redemption / a fee reversal
    # (#527): still a refund, but it belongs to no Head.
    cashback: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    head_id: Mapped[str | None] = mapped_column(ForeignKey("finance_heads.id"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("finance_accounts.id"), nullable=True)
    merchant: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="posted", server_default="posted"
    )
    external_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    tags: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    counterparty: Mapped[str | None] = mapped_column(String(200), nullable=True)
    counter_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_accounts.id", name="fk_finance_transactions_counter_account_id"),
        nullable=True,
    )
    place: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_question: Mapped[str | None] = mapped_column(String(500), nullable=True)
    review_options: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    user_edited: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    # The trip tag on this row is the owner's call (#361): they removed it, or
    # wrote one themselves. The derived trip never adds, changes or strips it,
    # even if ``user_edited`` is later cleared.
    trip_opt_out: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    # Which way a ``family`` row's money went: ``out`` (sent) or ``in``
    # (received). NULL on every other type; the service keeps the two in step.
    flow: Mapped[str | None] = mapped_column(String(3), nullable=True)


class FinanceTaskBudget(OwnedBase, TimestampMixin):
    """The optional Planned cost attached to a task.

    Finance owns this row; the task id is a detached string with no foreign key
    so the tasks domain's purge cannot delete money history (ADR-0054). Actual
    cost is derived from the Expenses linked by ``FinanceTransaction.task_id``.
    """

    __tablename__ = "finance_task_budgets"
    __table_args__ = (
        # The unique constraint already provides the (user_id, task_id) index.
        UniqueConstraint("user_id", "task_id", name="uq_finance_task_budgets_user_task"),
        CheckConstraint("planned_minor >= 0", name="ck_finance_task_budgets_planned"),
    )

    task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    planned_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_head_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_heads.id"), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY
    )


class FinanceBill(OwnedBase, TimestampMixin):
    """A known upcoming charge (subscription, EMI, insurance, rent).

    ``due_on`` is the next/current due date; ``recurrence`` lets the Available
    read roll a monthly or yearly bill forward without the owner editing it. A
    card's annual fee is a yearly Bill whose ``account_id`` is that card.

    ``payee_match_key`` (``normalize.payee_match_key``) is how the Expenses that pay
    the Bill attach: derived per cycle, never linked by hand. ``benefit_rule`` (#520,
    e.g. ``{"kind": "percent_off", "rate": 0.10, "payee_match_key": "pantaloons"}``)
    derives a saving on every matching Expense; ``renewal_prompt`` (#521) is read by
    the renewal reminder.
    """

    __tablename__ = "finance_bills"
    __table_args__ = (
        CheckConstraint(
            "recurrence IN ('none', 'monthly', 'yearly')", name="ck_finance_bills_recurrence"
        ),
        CheckConstraint(
            "renewal_prompt IN ('on', 'never')", name="ck_finance_bills_renewal_prompt"
        ),
        CheckConstraint("amount_minor >= 0", name="ck_finance_bills_amount"),
        Index("ix_finance_bills_user_active", "user_id", "is_active"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    recurrence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="none", server_default="none"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )
    head_id: Mapped[str | None] = mapped_column(ForeignKey("finance_heads.id"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("finance_accounts.id"), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY
    )
    payee_match_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    benefit_rule: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    renewal_prompt: Mapped[str] = mapped_column(
        String(10), nullable=False, default="on", server_default="on"
    )


class FinanceValueLink(OwnedBase, TimestampMixin):
    """ "This Expense saved or earned ₹X thanks to this Bill" (#520).

    Only the owner's **manual** links are stored (``derived`` is false); the
    savings a ``benefit_rule`` derives and a card's cashback credits are computed on
    read by ``bill_value`` and never written here. ``transaction_id`` is the Expense
    the link hangs off (optional); a soft-deleted Expense drops its link from every
    read. ``occurred_on`` is the day the value arrived, which decides the cycle.
    """

    __tablename__ = "finance_value_links"
    __table_args__ = (
        CheckConstraint("kind IN ('saved', 'earned')", name="ck_finance_value_links_kind"),
        CheckConstraint("amount_minor > 0", name="ck_finance_value_links_amount"),
        Index("ix_finance_value_links_user_bill", "user_id", "bill_id"),
        Index("ix_finance_value_links_user_transaction", "user_id", "transaction_id"),
    )

    bill_id: Mapped[str] = mapped_column(
        ForeignKey("finance_bills.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_transactions.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    derived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class FinanceSettings(OwnedBase, TimestampMixin):
    """Per-owner money settings: the payday day and the buffer floor.

    Defaults are the owner's known setup (payday 29, ₹10,000 buffer) but both
    are edited in the Money workspace; nothing hard-codes them in the reads.
    """

    __tablename__ = "finance_settings"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_finance_settings_user"),
        CheckConstraint("payday_day BETWEEN 1 AND 31", name="ck_finance_settings_payday_day"),
        CheckConstraint("buffer_minor >= 0", name="ck_finance_settings_buffer"),
    )

    payday_day: Mapped[int] = mapped_column(
        Integer, nullable=False, default=DEFAULT_PAYDAY_DAY, server_default=str(DEFAULT_PAYDAY_DAY)
    )
    buffer_minor: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_BUFFER_MINOR,
        server_default=str(DEFAULT_BUFFER_MINOR),
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY
    )
    # The CAS PDF passwords (#359), Fernet-encrypted through the capture seam:
    # one for depository statements (NSDL/CDSL, usually the PAN) and one for
    # registrar statements (CAMS/KFintech, chosen by the owner). Write-only: no
    # read ever returns them, only whether each is set.
    cas_depository_password_encrypted: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True
    )
    cas_rta_password_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Legacy (#528): the old Statement identity blob. Nothing writes or reads it since
    # #543 moved these details to private facts in Memory (ADR-0058); kept only so the
    # 2026_11_23 migration can downgrade. The two CAS password columns above likewise.
    statement_identity_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # The owner's home city override (#361); NULL means inferred from spending.
    home_city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # The salary (#558), for Available's "after salary": learned from the bank balance
    # notices (the rise around payday no booked row explains, ``salary_stated`` false)
    # or told to the Assistant (``salary_stated`` true). ``salary_seen_on`` is the day
    # it landed (learned) or was told (stated). Written only through ``salary.record``.
    salary_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_seen_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    salary_stated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )


class FinancePayeeRule(OwnedBase, TimestampMixin):
    """What the owner taught Jarvis about one payee.

    ``match_key`` is the normalised counterparty/merchant key from
    ``normalize.payee_match_key`` and is unique per owner; ``label`` is the
    human name the rule was made from. Every target field is optional: a rule
    may only set the Head, or only mark a payee as an investment.
    """

    __tablename__ = "finance_payee_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "match_key", name="uq_finance_payee_rules_user_key"),
        CheckConstraint(
            "direction IS NULL OR "
            "direction IN ('expense', 'refund', 'income', 'transfer', 'investment', 'family')",
            name="ck_finance_payee_rules_direction",
        ),
    )

    match_key: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    head_id: Mapped[str | None] = mapped_column(ForeignKey("finance_heads.id"), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tags: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)


class FinanceRuleUndo(OwnedBase):
    """One-shot snapshot that undoes a "always for this payee" (#357).

    ``id`` is the undo token. ``rows`` holds the prior head/direction/tags/title/
    status/My share of every row the rule changed; ``rule_before`` is the rule as
    it was (``NULL`` when the rule was created by this action). ``rule_id`` is a
    detached string so deleting the rule in settings never breaks the snapshot.
    Consumed on use and expired after 24 hours.
    """

    __tablename__ = "finance_rule_undos"
    __table_args__ = (Index("ix_finance_rule_undos_user", "user_id"),)

    rule_id: Mapped[str] = mapped_column(String(36), nullable=False)
    rule_before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rows: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class FinanceDismissedSuggestion(OwnedBase):
    """A Suggested Bill the owner turned down as "Not a bill" (#533).

    One row per (owner, ``payee_match_key``); the detector never suggests that key
    again, a card's annual-fee suggestion included. Deleting the row is the undo.
    """

    __tablename__ = "finance_dismissed_suggestions"
    __table_args__ = (
        UniqueConstraint("user_id", "payee_match_key", name="uq_finance_dismissed_suggestion"),
    )

    payee_match_key: Mapped[str] = mapped_column(String(200), nullable=False)


class FinanceHolding(OwnedBase, TimestampMixin):
    """What the owner holds, as of the last CAS statement of its scope (#359).

    One row per instrument (and folio / demat account) of the statement that
    is current for its scope; a newer statement of the same scope replaces the
    whole set, and an older one never touches it. ``units`` is a decimal
    string (fund units carry three or four places) and ``value_minor`` is the
    statement's own valuation in paise — never priced live. ``account_ref`` is
    the folio or demat account the row sits in; ``source_record_id`` is the
    evidence the statement came from. Holdings never count in spending,
    Available or Invested (those are money moved, this is what is held).
    """

    __tablename__ = "finance_holdings"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('equity', 'etf', 'mutual_fund', 'bond', 'other')",
            name="ck_finance_holdings_kind",
        ),
        CheckConstraint(
            "cas_kind IN ('nsdl', 'cdsl', 'cams', 'kfintech')",
            name="ck_finance_holdings_cas_kind",
        ),
        CheckConstraint("value_minor >= 0", name="ck_finance_holdings_value"),
        CheckConstraint(
            "holding_form IN ('demat', 'folio')", name="ck_finance_holdings_holding_form"
        ),
        Index("ix_finance_holdings_user_statement", "user_id", "statement_id"),
    )

    statement_id: Mapped[str] = mapped_column(
        ForeignKey("finance_cas_statements.id", ondelete="CASCADE"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(36), nullable=False)
    cas_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    isin: Mapped[str] = mapped_column(String(12), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    units: Mapped[str] = mapped_column(String(40), nullable=False)
    price: Mapped[str | None] = mapped_column(String(40), nullable=True)
    value_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # "demat" (held in a demat account) or "folio" (a non-demat fund folio):
    # the read lets the newer scope's folios stand in for the other's.
    holding_form: Mapped[str] = mapped_column(
        String(8), nullable=False, default="demat", server_default="demat"
    )
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
