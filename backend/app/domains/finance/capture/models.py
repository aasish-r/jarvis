"""Capture-side persistence: mail connection, cursor, evidence and candidates.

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

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

CAPTURE_SOURCES = ("gmail", "phone", "sms")

CONNECTION_STATUSES = ("active", "reauth_required", "revoked")

CANDIDATE_STATUSES = ("staged", "auto_posted", "approved", "ignored", "merged")

CANDIDATE_KINDS = ("expense", "refund", "income", "transfer", "unknown")


class FinanceMailConnection(OwnedBase, TimestampMixin):
    """The owner's separate Gmail grant for capture.

    One row per owner (a re-connect replaces it). Only the refresh token is
    persisted, Fernet-encrypted through the capture crypto seam; access tokens
    are never stored. ``status`` mirrors the Calendar connection lifecycle so
    the owner sees the same ``reauth_required`` banner semantics. The label is
    the contract between the mailbox filter and the sync (ADR-0055).
    """

    __tablename__ = "finance_mail_connections"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_finance_mail_connections_user_id"),
        CheckConstraint(
            "status IN ('active', 'reauth_required', 'revoked')",
            name="ck_finance_mail_connections_status",
        ),
    )

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    refresh_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    scopes: Mapped[str] = mapped_column(String(500), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False, server_default="Jarvis/Finance")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="active", server_default="active"
    )
    connected_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_sync_error: Mapped[str | None] = mapped_column(String(255), nullable=True)


class FinanceImportCursor(OwnedBase, TimestampMixin):
    """The per-source watermark for an incremental capture sync.

    ``watermark`` is opaque to the domain (a Gmail history id today); storing it
    separately from the connection keeps the sync source-agnostic for the later
    Android ticket. ``last_error`` keeps the last failure visible without
    discarding the last successful watermark, so a missed pass self-heals.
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
            "kind IN ('expense', 'refund', 'income', 'transfer', 'unknown')",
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
    parser_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    suggested_head_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_heads.id"), nullable=True
    )
    transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("finance_transactions.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ignored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
