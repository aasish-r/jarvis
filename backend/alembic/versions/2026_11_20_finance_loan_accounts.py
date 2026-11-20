"""Money: loan accounts and lender valuation reports (#541)

Additive only. ``finance_accounts.kind`` also allows ``loan``: an account owed to
a lender (a loan against securities). Its balance is the outstanding owed and is
never part of Available. ``finance_loan_reports`` holds one lender valuation
report email's import state and the figures it states (loan account number,
sanction, outstanding, interest, charges, drawing power, shortfall, DP-to-loan,
pledged value). No PDF bytes and no report text are stored.

Revision ID: 2026_11_20_finance_loan_accounts
Revises: 2026_11_19_finance_dismissed_suggestions
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_20_finance_loan_accounts"
down_revision: str | Sequence[str] | None = "2026_11_19_finance_dismissed_suggestions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_KINDS = "kind IN ('bank', 'credit_card', 'investment', 'wallet')"
_NEW_KINDS = "kind IN ('bank', 'credit_card', 'investment', 'wallet', 'loan')"


def upgrade() -> None:
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _NEW_KINDS)

    op.create_table(
        "finance_loan_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("lender", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("account_ref", sa.String(length=32), nullable=True),
        sa.Column("sanction_minor", sa.BigInteger(), nullable=True),
        sa.Column("outstanding_minor", sa.BigInteger(), nullable=True),
        sa.Column("outstanding_interest_minor", sa.BigInteger(), nullable=True),
        sa.Column("outstanding_charges_minor", sa.BigInteger(), nullable=True),
        sa.Column("drawing_power_minor", sa.BigInteger(), nullable=True),
        sa.Column("available_for_disbursement_minor", sa.BigInteger(), nullable=True),
        sa.Column("shortfall_minor", sa.BigInteger(), nullable=True),
        sa.Column("dp_to_loan_percent", sa.String(length=16), nullable=True),
        sa.Column("pledged_value_minor", sa.BigInteger(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'needs_password', 'wrong_password', 'ok', 'superseded', "
            "'unreadable', 'not_report', 'failed')",
            name="ck_finance_loan_reports_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["source_record_id"], ["finance_source_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["account_id"], ["finance_accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_record_id", name="uq_finance_loan_reports_source_record"),
    )
    op.create_index(
        "ix_finance_loan_reports_user_status",
        "finance_loan_reports",
        ["user_id", "status"],
    )
    op.create_index(
        "ix_finance_loan_reports_account",
        "finance_loan_reports",
        ["account_id", "as_of"],
    )


def downgrade() -> None:
    op.drop_index("ix_finance_loan_reports_account", table_name="finance_loan_reports")
    op.drop_index("ix_finance_loan_reports_user_status", table_name="finance_loan_reports")
    op.drop_table("finance_loan_reports")
    # A loan must not become money on hand: it returns as an archived bank.
    op.execute("UPDATE finance_accounts SET kind = 'bank', is_archived = 1 WHERE kind = 'loan'")
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _OLD_KINDS)
