"""Capture-side persistence: Gmail connection, cursor, evidence and review candidates.

These tables are deliberately finance-owned and separate from the ledger
(ADR-0055). A source record is the immutable evidence of one raw capture: the
raw body is stored Fernet-encrypted, never logged, never enters a prompt, and is
never mutated — parsers are re-run from it when they improve. Cursors make the
scheduler sync watermark-driven, and candidates are the review queue: a staged
row is what #327's review strip accepts or ignores.

No candidate or source record is ever read by the spending or Available reads;
only the canonical ``finance_transactions`` row counts. Disconnect deletes the
credential, cursors, candidates and raw evidence while keeping the canonical
ledger rows the owner already reviewed (ADR-0055).
"""

from __future__ import annotations

import uuid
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
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedBase, TimestampMixin

# ``phone``/``sms`` are retired (phone capture removed, #351) but stay valid so
# existing rows keep satisfying the CHECK constraint; only ``gmail`` is written.
CAPTURE_SOURCES = ("gmail", "phone", "sms")

CONNECTION_STATUSES = ("active", "reauth_required")

BACKFILL_STATES = ("idle", "running", "done")

# Where a piece of evidence is in the extraction pipeline (#354 consumes
# ``pending``): ``pending`` -> ``processing`` (claimed by one pass) ->
# ``extracted`` | ``ignored`` | ``failed`` (or back to ``pending`` to retry).
PARSE_STATES = ("pending", "processing", "extracted", "ignored", "failed")

# Where one CAS statement is in the holdings import (#359). ``needs_password``
# and ``wrong_password`` go back to ``pending`` when the owner saves a password;
# ``suspect`` is a partial-looking statement that kept the previous snapshot.
CAS_STATEMENT_STATUSES = (
    "pending",
    "needs_password",
    "wrong_password",
    "ok",
    "superseded",
    "suspect",
    "unreadable",
    "not_cas",
    "failed",
)

CANDIDATE_STATUSES = ("staged", "auto_posted", "approved", "ignored", "merged")

CANDIDATE_KINDS = ("expense", "refund", "income", "transfer", "investment", "unknown")

# What the extraction pass read an email as (#354). Money-moving kinds may book
# once code verifies them; a receipt is kept for enrichment (#356) and never
# books alone; the rest are evidence only.
EMAIL_KINDS = (
    "bank_alert",
    "card_alert",
    "upi_alert",
    "merchant_receipt",
    "investment_confirmation",
    "statement",
    "otp",
    "promo",
    "failed_or_declined",
    "other",
)


class FinanceGmailConnection(OwnedBase, TimestampMixin):
    """The owner's separate Gmail grant for finance evidence (ADR-0055).

    One row per owner. Only the refresh token is persisted, Fernet-encrypted
    through the capture crypto seam; access tokens are never stored. ``status``
    mirrors the Calendar lifecycle (``reauth_required`` on ``invalid_grant``).
    The sync position lives here too: ``history_id`` is the incremental
    watermark, and ``backfill_*`` is the 24-month import (a paged
    ``messages.list`` newest first: the broad Jarvis-composed query for the
    first six months, then a one-time backward extension from bank senders).
    Disconnect deletes this row (the credential); evidence stays.
    """

    __tablename__ = "finance_gmail_connections"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_finance_gmail_connections_user_id"),
        CheckConstraint(
            "status IN ('active', 'reauth_required')",
            name="ck_finance_gmail_connections_status",
        ),
        CheckConstraint(
            "backfill_state IN ('idle', 'running', 'done')",
            name="ck_finance_gmail_connections_backfill_state",
        ),
    )

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    refresh_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    scopes: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="active", server_default="active"
    )
    connected_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_sync_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    history_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # When the history watermark was last known complete: the incremental
    # query window starts here, so a backlog or a reauth gap loses nothing.
    history_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Set after a history expiry: the running backfill re-scans from here
    # instead of the original (reported) backfill window.
    rescan_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # JSON {message_id: failed fetch attempts} for messages Gmail would not return.
    fetch_retries: Mapped[str | None] = mapped_column(Text, nullable=True)
    backfill_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="running", server_default="running"
    )
    backfill_window_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    # While set, the running backfill is the one-time backward extension: it
    # reads [backfill_window_start, backfill_extend_before) from bank senders only.
    backfill_extend_before: Mapped[date | None] = mapped_column(Date, nullable=True)
    backfill_page_token: Mapped[str | None] = mapped_column(String(512), nullable=True)
    backfill_imported: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


class FinanceImportCursor(OwnedBase, TimestampMixin):
    """The per-source watermark for an incremental capture sync.

    ``watermark`` is opaque to the domain (a per-source sync position); storing it
    separately from the parser keeps the ingest cursor source-agnostic. ``last_error``
    keeps the last failure visible without discarding the last successful
    watermark, so a missed pass self-heals.
    """

    __tablename__ = "finance_import_cursors"
    __table_args__ = (
        UniqueConstraint("user_id", "source", name="uq_finance_import_cursors_user_source"),
    )

    source: Mapped[str] = mapped_column(String(20), nullable=False)
    watermark: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)


class FinanceSourceRecord(OwnedBase, TimestampMixin):
    """One immutable raw capture — the evidence behind a candidate/Expense.

    ``raw_body_encrypted`` is only ever written once. ``parser_version`` and
    ``parse_note`` are metadata written when a parse runs; a re-sync never
    duplicates the row (unique per owner + source + external message id), which
    is the pipeline's idempotency key.
    """

    __tablename__ = "finance_source_records"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "source",
            "external_message_id",
            name="uq_finance_source_records_identity",
        ),
        Index("ix_finance_source_records_user_received", "user_id", "received_at"),
        CheckConstraint(
            "source IN ('gmail', 'phone', 'sms')",
            name="ck_finance_source_records_source",
        ),
        CheckConstraint(
            "parse_state IN ('pending', 'processing', 'extracted', 'ignored', 'failed')",
            name="ck_finance_source_records_parse_state",
        ),
    )

    source: Mapped[str] = mapped_column(String(20), nullable=False)
    external_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    sender: Mapped[str | None] = mapped_column(String(320), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raw_body_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    parse_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # DKIM-authenticated signing domain from Gmail's Authentication-Results
    # (``dkim=pass header.d=...``); null when absent or failed. The extraction
    # gate trusts this, never the display From.
    dkim_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    parse_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    # JSON list of PDF attachment metadata (Gmail attachment id, filename, size,
    # mime); the bytes are fetched on demand by a later ticket, never stored.
    attachments_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What the extraction pass (#354) read: the email kind (``EMAIL_KINDS``), a
    # header-style summary with no body text ("HDFC card alert · ₹3,883 · …"),
    # the model that read it (``parser_version`` holds the prompt version) and
    # the structured extraction + verification JSON, Fernet-encrypted.
    kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str | None] = mapped_column(String(255), nullable=True)
    extraction_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extraction_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Failed extraction attempts; the record turns ``failed`` after three.
    parse_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


class FinanceCaptureCandidate(OwnedBase, TimestampMixin):
    """A parsed candidate waiting for review, or the record of how it was booked.

    ``staged`` rows are the review queue (never counted anywhere); a strong
    deterministic match becomes ``auto_posted`` with a canonical transaction, a
    human decision becomes ``approved``/``ignored``, and a duplicate merges into
    the existing transaction (``merged``). ``source_record_id`` is unique: one
    raw capture produces exactly one candidate, so a re-sync cannot duplicate.
    """

    __tablename__ = "finance_capture_candidates"
    __table_args__ = (
        UniqueConstraint("source_record_id", name="uq_finance_capture_candidates_source_record"),
        CheckConstraint(
            "status IN ('staged', 'auto_posted', 'approved', 'ignored', 'merged')",
            name="ck_finance_capture_candidates_status",
        ),
        CheckConstraint(
            "kind IN ('expense', 'refund', 'income', 'transfer', 'investment', 'unknown')",
            name="ck_finance_capture_candidates_kind",
        ),
        Index("ix_finance_capture_candidates_user_status", "user_id", "status"),
        Index("ix_finance_capture_candidates_user_ref", "user_id", "reference_id"),
        Index("ix_finance_capture_candidates_user_date", "user_id", "occurred_on"),
    )

    source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_record_id: Mapped[str] = mapped_column(
        ForeignKey("finance_source_records.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="staged", server_default="staged"
    )
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown", server_default="unknown"
    )
    trusted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    amount_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    direction: Mapped[str | None] = mapped_column(String(20), nullable=True)
    merchant: Mapped[str | None] = mapped_column(String(200), nullable=True)
    occurred_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("finance_accounts.id"), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # The time of day the alert states ("10:17:09", 24-hour; ``verify.stated_time``):
    # two alerts on one account, day and amount that state different times are two
    # payments, never a repeat. ``None`` (older rows, alerts with no time) tells nothing.
    stated_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    suggested_head_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_heads.id"), nullable=True
    )
    transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_transactions.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Why it staged (JSON list of verify reasons): investment pairing posts a
    # staged debit only when every open reason is one a confirmation answers.
    review_reasons: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ignored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class FinanceCasStatement(OwnedBase, TimestampMixin):
    """One CAS email's journey through the holdings import (#359).

    One row per evidence record (unique), so the import is idempotent per
    message: ``ok`` statements own the holdings of their scope until a newer
    one supersedes them; ``needs_password`` / ``wrong_password`` are the
    owner-facing prompts and return to ``pending`` when a password is saved.
    The PDF itself is never stored — only this state and the parsed holdings.
    """

    __tablename__ = "finance_cas_statements"
    __table_args__ = (
        UniqueConstraint("source_record_id", name="uq_finance_cas_statements_source_record"),
        CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'superseded', "
            "'suspect', 'unreadable', 'not_cas', 'failed')",
            name="ck_finance_cas_statements_status",
        ),
        CheckConstraint(
            "cas_kind IN ('nsdl', 'cdsl', 'cams', 'kfintech')",
            name="ck_finance_cas_statements_cas_kind",
        ),
        Index("ix_finance_cas_statements_user_status", "user_id", "status"),
    )

    source_record_id: Mapped[str] = mapped_column(
        ForeignKey("finance_source_records.id", ondelete="CASCADE"), nullable=False
    )
    cas_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    holdings_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    unparsed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    total_value_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # What this statement waits on while locked (#543): a ``WaitingOn`` dict from
    # ``capture/unlock_contract.py`` (``need: fact`` or ``need: password``), never a
    # value. ``None`` when nothing is missing.
    waiting_on: Mapped[dict | None] = mapped_column(JSON, nullable=True)


# Where one card statement is in the facts import (#528). ``needs_password`` and
# ``wrong_password`` wait on the owner (``waiting_on`` says for what); they return to
# ``pending`` when a ``statement_unlock`` bell answer supplies it (``unlock_answers``).
CARD_STATEMENT_STATUSES = (
    "pending",
    "needs_password",
    "wrong_password",
    "ok",
    "duplicate",
    "unreadable",
    "not_statement",
    "failed",
)


class FinanceCardStatement(OwnedBase, TimestampMixin):
    """One card statement email and the facts read from it (#528).

    One row per evidence record (unique), so the import is idempotent per message,
    and per ``(account_id, period_end)`` an ``ok`` row is the cycle's facts (a
    re-sent statement is ``duplicate``). The PDF is never stored, and neither is any
    text of it: only these figures, and ``lines_json``, the fee and cashback lines
    as ``{kind, on, amount_minor}`` so alert-captured rows can be matched at read
    time (alerts may arrive after the statement). Reward points are a balance only.
    """

    __tablename__ = "finance_card_statements"
    __table_args__ = (
        UniqueConstraint("source_record_id", name="uq_finance_card_statements_source_record"),
        CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'duplicate', "
            "'unreadable', 'not_statement', 'failed')",
            name="ck_finance_card_statements_status",
        ),
        Index("ix_finance_card_statements_user_status", "user_id", "status"),
        Index("ix_finance_card_statements_account", "account_id", "period_end"),
    )

    source_record_id: Mapped[str] = mapped_column(
        ForeignKey("finance_source_records.id", ondelete="CASCADE"), nullable=False
    )
    issuer: Mapped[str] = mapped_column(String(80), nullable=False)
    account_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_accounts.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_due_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    min_due_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    annual_fee_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    late_fee_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    gst_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    cashback_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    reward_points: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    lines_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # What this statement waits on while locked (#543): a ``WaitingOn`` dict from
    # ``capture/unlock_contract.py`` (``need: fact`` or ``need: password``), never a
    # value. ``None`` when nothing is missing.
    waiting_on: Mapped[dict | None] = mapped_column(JSON, nullable=True)


# Where one lender valuation report is in the loan import (#541). ``superseded`` is
# an ``ok`` report a newer one replaced; an older report that arrives late is
# ``superseded`` straight away and never touches the loan. ``needs_password`` and
# ``wrong_password`` exist in case the lender protects the PDF.
LOAN_REPORT_STATUSES = (
    "pending",
    "needs_password",
    "wrong_password",
    "ok",
    "superseded",
    "unreadable",
    "not_report",
    "failed",
)


# What kind of loan a report describes (#541, ADR-0057); mirrors the CHECK
# ``ck_finance_loan_reports_kind``. ``credit_line`` is a revolving limit drawn
# against (a loan against securities that is not pledge-led, an overdraft).
LOAN_KINDS: tuple[str, ...] = (
    "securities",
    "home",
    "personal",
    "vehicle",
    "education",
    "gold",
    "business",
    "credit_line",
    "other",
)


class FinanceLoanReport(OwnedBase, TimestampMixin):
    """One lender report and the loan figures read from it (#541, ADR-0057).

    Any lender's report fits: the model reads it and code grounds every figure
    against the source text, so a column holds what the report states or ``None``.
    One row per evidence record (unique), so the import is idempotent per message.
    The newest ``ok`` report by ``as_of`` (the report's "as on" date, then
    ``received_at``) owns the loan account's figures, the way the newest CAS owns
    holdings: it sets the account's ``balance_minor`` to ``outstanding_minor`` and
    every other loan figure is read from it. An older report never overwrites a newer
    one. The PDF and its text are never stored, only these figures.

    ``lender`` is the DKIM signer's display name ("Bajaj Finserv", "HDFC Bank") and
    is the account's institution; ``lender_name`` is the name the report states and
    is never trusted for identity. ``account_ref`` is the lender's loan account
    number and the loan account is keyed on its last four digits in
    ``finance_accounts.last4``, the way a card is. Interest and charges are recorded
    here, on the loan, and never booked as spending. All money is paise; percents are
    decimal strings as the report states them, never floats.

    Secured and revolving figures are ``None`` for a term loan:
    ``pledged_value_minor`` is the collateral's stated value, ``dp_to_loan_percent``
    the stated coverage percent, ``drawing_power_minor`` the limit or drawing power
    of a credit line. A positive ``shortfall_minor`` or a coverage below 100 means the
    loan is short. ``facts_json`` is a list of grounded ``{"label", "value"}`` pairs
    the report states beyond these columns; only the Assistant reads it.
    """

    __tablename__ = "finance_loan_reports"
    __table_args__ = (
        UniqueConstraint("source_record_id", name="uq_finance_loan_reports_source_record"),
        CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'superseded', "
            "'unreadable', 'not_report', 'failed')",
            name="ck_finance_loan_reports_status",
        ),
        CheckConstraint(
            "loan_kind IN (" + ", ".join(f"'{k}'" for k in LOAN_KINDS) + ")",
            name="ck_finance_loan_reports_kind",
        ),
        Index("ix_finance_loan_reports_user_status", "user_id", "status"),
        Index("ix_finance_loan_reports_account", "account_id", "as_of"),
    )

    source_record_id: Mapped[str] = mapped_column(
        ForeignKey("finance_source_records.id", ondelete="CASCADE"), nullable=False
    )
    lender: Mapped[str] = mapped_column(String(80), nullable=False)
    lender_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    loan_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    account_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_accounts.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    account_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sanction_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    outstanding_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    outstanding_interest_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    outstanding_charges_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    drawing_power_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    available_for_disbursement_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    shortfall_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    dp_to_loan_percent: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pledged_value_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    emi_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    next_due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    interest_rate_percent: Mapped[str | None] = mapped_column(String(16), nullable=True)
    facts_json: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # What this statement waits on while locked (#543): a ``WaitingOn`` dict from
    # ``capture/unlock_contract.py`` (``need: fact`` or ``need: password``), never a
    # value. ``None`` when nothing is missing.
    waiting_on: Mapped[dict | None] = mapped_column(JSON, nullable=True)


# A statement password format (#543): a token recipe shared by every owner, since
# it holds no personal data. ``seed`` rows come from the built-in pattern table,
# ``research`` rows from a web lookup (``candidate`` until one opens a real PDF),
# ``learned`` rows from a password the owner typed that a recipe rebuilt.
STATEMENT_FORMAT_KINDS = ("card", "loan", "cas")
STATEMENT_FORMAT_ORIGINS = ("seed", "research", "learned")
STATEMENT_FORMAT_STATUSES = ("candidate", "verified", "failed")


class StatementFormat(Base, TimestampMixin):
    """One issuer's password recipe for one document kind (#543). Global, not owner-scoped.

    ``recipe`` is a list of token names from ``capture/recipes.py`` (e.g.
    ``["NAME4_UPPER", "DDMM"]``), never a password or a fact. ``issuer`` is the
    issuer's display key (the card issuer or the DKIM signer's display name).
    ``researched_at`` stamps every row a research run wrote, so an issuer is looked
    up at most once a week; ``verified_at`` is when the recipe first opened a PDF.
    """

    __tablename__ = "statement_formats"
    __table_args__ = (
        CheckConstraint(
            "kind IN (" + ", ".join(f"'{k}'" for k in STATEMENT_FORMAT_KINDS) + ")",
            name="ck_statement_formats_kind",
        ),
        CheckConstraint(
            "origin IN (" + ", ".join(f"'{o}'" for o in STATEMENT_FORMAT_ORIGINS) + ")",
            name="ck_statement_formats_origin",
        ),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in STATEMENT_FORMAT_STATUSES) + ")",
            name="ck_statement_formats_status",
        ),
        Index("ix_statement_formats_issuer_kind", "issuer", "kind", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    issuer: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    recipe: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="candidate", server_default="candidate"
    )
    researched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
