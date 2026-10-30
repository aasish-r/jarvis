"""Gmail capture: mail connection, watermark cursors, evidence and review (#330).

Adds the finance-owned capture tables. Evidence is immutable raw evidence
(Fernet-encrypted body), cursors are source-agnostic watermarks for the
scheduler sync, and candidates are the human review queue. Nothing here is read
by the Available or spending reads; only a canonical transaction counts
(ADR-0055). The connection is a separate Google grant from Calendar, with its
own encrypted refresh token.

Revision ID: 2026_10_31_finance_capture
Revises: 2026_10_30_finance_ledger
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_31_finance_capture"
down_revision: str | Sequence[str] | None = "2026_10_30_finance_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "finance_mail_connections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("refresh_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("scopes", sa.String(length=500), nullable=False),
        sa.Column(
            "label",
            sa.String(length=120),
            server_default="Jarvis/Finance",
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), server_default="active", nullable=False),
        sa.Column(
            "connected_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_error", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'reauth_required', 'revoked')",
            name="ck_finance_mail_connections_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_finance_mail_connections_user_id"),
    )

    op.create_table(
        "finance_import_cursors",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("watermark", sa.String(length=128), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source", name="uq_finance_import_cursors_user_source"),
    )

    op.create_table(
        "finance_source_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("external_message_id", sa.String(length=255), nullable=False),
        sa.Column("sender", sa.String(length=320), nullable=True),
        sa.Column("subject", sa.String(length=500), nullable=True),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("raw_body_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("parser_version", sa.String(length=40), nullable=True),
        sa.Column("parse_note", sa.String(length=255), nullable=True),
        sa.Column("parsed_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('gmail', 'phone', 'sms')",
            name="ck_finance_source_records_source",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "source",
            "external_message_id",
            name="uq_finance_source_records_identity",
        ),
    )
    op.create_index(
        "ix_finance_source_records_user_received",
        "finance_source_records",
        ["user_id", "received_at"],
    )

    op.create_table(
        "finance_capture_candidates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="staged", nullable=False),
        sa.Column("kind", sa.String(length=20), server_default="unknown", nullable=False),
        sa.Column("trusted", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=True),
        sa.Column("direction", sa.String(length=20), nullable=True),
        sa.Column("merchant", sa.String(length=200), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=True),
        sa.Column("account_last4", sa.String(length=4), nullable=True),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column("reference_id", sa.String(length=200), nullable=True),
        sa.Column("parser_version", sa.String(length=40), nullable=True),
        sa.Column("suggested_head_id", sa.String(length=36), nullable=True),
        sa.Column("transaction_id", sa.String(length=36), nullable=True),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("ignored_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('staged', 'auto_posted', 'approved', 'ignored', 'merged')",
            name="ck_finance_capture_candidates_status",
        ),
        sa.CheckConstraint(
            "kind IN ('expense', 'refund', 'income', 'transfer', 'unknown')",
            name="ck_finance_capture_candidates_kind",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["finance_accounts.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["finance_source_records.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["suggested_head_id"],
            ["finance_heads.id"],
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["finance_transactions.id"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_record_id", name="uq_finance_capture_candidates_source_record"
        ),
    )
    op.create_index(
        "ix_finance_capture_candidates_user_status",
        "finance_capture_candidates",
        ["user_id", "status"],
    )
    op.create_index(
        "ix_finance_capture_candidates_user_ref",
        "finance_capture_candidates",
        ["user_id", "reference_id"],
    )
    op.create_index(
        "ix_finance_capture_candidates_user_date",
        "finance_capture_candidates",
        ["user_id", "occurred_on"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_finance_capture_candidates_user_date", table_name="finance_capture_candidates"
    )
    op.drop_index(
        "ix_finance_capture_candidates_user_ref", table_name="finance_capture_candidates"
    )
    op.drop_index(
        "ix_finance_capture_candidates_user_status", table_name="finance_capture_candidates"
    )
    op.drop_table("finance_capture_candidates")
    op.drop_index(
        "ix_finance_source_records_user_received", table_name="finance_source_records"
    )
    op.drop_table("finance_source_records")
    op.drop_table("finance_import_cursors")
    op.drop_table("finance_mail_connections")
