"""Money T9: investment holdings from CAS statements (#359)

Additive only. ``finance_settings`` gains the Fernet-encrypted CAS PDF
passwords, one per scope (depository / registrar; write-only, reads say only
whether each is set). ``finance_cas_statements`` records one CAS email's import
state (one row per evidence record: pending, needs_password, wrong_password, ok,
superseded, suspect, unreadable, not_cas, failed)
and ``finance_holdings`` holds the parsed snapshot of the statement that is
current for its scope. No PDF bytes are stored anywhere.

Revision ID: 2026_11_16_finance_holdings
Revises: 2026_11_16_finance_rule_undo
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_holdings"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_rule_undo"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CAS_KINDS = "cas_kind IN ('nsdl', 'cdsl', 'cams', 'kfintech')"


def upgrade() -> None:
    with op.batch_alter_table("finance_settings") as batch:
        batch.add_column(
            sa.Column("cas_depository_password_encrypted", sa.LargeBinary(), nullable=True)
        )
        batch.add_column(sa.Column("cas_rta_password_encrypted", sa.LargeBinary(), nullable=True))

    op.create_table(
        "finance_cas_statements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("cas_kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("holdings_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unparsed_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_value_minor", sa.BigInteger(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'superseded', "
            "'suspect', 'unreadable', 'not_cas', 'failed')",
            name="ck_finance_cas_statements_status",
        ),
        sa.CheckConstraint(_CAS_KINDS, name="ck_finance_cas_statements_cas_kind"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["source_record_id"], ["finance_source_records.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_record_id", name="uq_finance_cas_statements_source_record"),
    )
    op.create_index(
        "ix_finance_cas_statements_user_status",
        "finance_cas_statements",
        ["user_id", "status"],
    )

    op.create_table(
        "finance_holdings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("statement_id", sa.String(length=36), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("cas_kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("isin", sa.String(length=12), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("units", sa.String(length=40), nullable=False),
        sa.Column("price", sa.String(length=40), nullable=True),
        sa.Column("value_minor", sa.BigInteger(), nullable=False),
        sa.Column("account_ref", sa.String(length=64), nullable=True),
        sa.Column("holding_form", sa.String(length=8), server_default="demat", nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('equity', 'etf', 'mutual_fund', 'bond', 'other')",
            name="ck_finance_holdings_kind",
        ),
        sa.CheckConstraint(_CAS_KINDS, name="ck_finance_holdings_cas_kind"),
        sa.CheckConstraint("value_minor >= 0", name="ck_finance_holdings_value"),
        sa.CheckConstraint(
            "holding_form IN ('demat', 'folio')", name="ck_finance_holdings_holding_form"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["statement_id"], ["finance_cas_statements.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_finance_holdings_user_statement",
        "finance_holdings",
        ["user_id", "statement_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_finance_holdings_user_statement", table_name="finance_holdings")
    op.drop_table("finance_holdings")
    op.drop_index("ix_finance_cas_statements_user_status", table_name="finance_cas_statements")
    op.drop_table("finance_cas_statements")
    with op.batch_alter_table("finance_settings") as batch:
        batch.drop_column("cas_rta_password_encrypted")
        batch.drop_column("cas_depository_password_encrypted")
