"""Money: card statements are read for fees, cashback and reward points (#528)

Additive only. ``finance_settings`` gains the Fernet-encrypted Statement identity
(one blob; write-only, reads say only which fields are set). ``finance_accounts``
gains the id of the password pattern that opened a card's statement and, when none
does, the owner's own per-card password (encrypted). ``finance_card_statements``
holds one card statement email's import state and the facts read from it. No PDF
bytes and no statement text are stored.

Revision ID: 2026_11_19_finance_card_statements
Revises: 2026_11_19_finance_bills_yearly
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_finance_card_statements"
down_revision: str | Sequence[str] | None = "2026_11_19_finance_bills_yearly"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_settings") as batch:
        batch.add_column(sa.Column("statement_identity_encrypted", sa.LargeBinary(), nullable=True))
    with op.batch_alter_table("finance_accounts") as batch:
        batch.add_column(sa.Column("statement_pattern_id", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("statement_password_encrypted", sa.LargeBinary(), nullable=True))

    op.create_table(
        "finance_card_statements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("issuer", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("total_due_minor", sa.BigInteger(), nullable=True),
        sa.Column("min_due_minor", sa.BigInteger(), nullable=True),
        sa.Column("annual_fee_minor", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("late_fee_minor", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("gst_minor", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("cashback_minor", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("reward_points", sa.BigInteger(), nullable=True),
        sa.Column("lines_json", sa.JSON(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'duplicate', "
            "'unreadable', 'not_statement', 'failed')",
            name="ck_finance_card_statements_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["source_record_id"], ["finance_source_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["account_id"], ["finance_accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_record_id", name="uq_finance_card_statements_source_record"),
    )
    op.create_index(
        "ix_finance_card_statements_user_status",
        "finance_card_statements",
        ["user_id", "status"],
    )
    op.create_index(
        "ix_finance_card_statements_account",
        "finance_card_statements",
        ["account_id", "period_end"],
    )


def downgrade() -> None:
    op.drop_index("ix_finance_card_statements_account", table_name="finance_card_statements")
    op.drop_index("ix_finance_card_statements_user_status", table_name="finance_card_statements")
    op.drop_table("finance_card_statements")
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_column("statement_password_encrypted")
        batch.drop_column("statement_pattern_id")
    with op.batch_alter_table("finance_settings") as batch:
        batch.drop_column("statement_identity_encrypted")
