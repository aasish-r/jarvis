"""Money: value links (#520)

Additive. ``finance_value_links`` holds the owner's manual "this Expense saved or
earned ₹X thanks to this Bill" rows. Derived value (a Bill's benefit rule, a card's
cashback) is computed on read and never stored. No existing table changes.

Revision ID: 2026_11_19_finance_value_links
Revises: 2026_11_19_finance_card_statements
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_finance_value_links"
down_revision: str | Sequence[str] | None = "2026_11_19_finance_card_statements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "finance_value_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("bill_id", sa.String(length=36), nullable=False),
        sa.Column("transaction_id", sa.String(length=36), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("derived", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('saved', 'earned')", name="ck_finance_value_links_kind"),
        sa.CheckConstraint("amount_minor > 0", name="ck_finance_value_links_amount"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["bill_id"], ["finance_bills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["finance_transactions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_finance_value_links_user_bill", "finance_value_links", ["user_id", "bill_id"]
    )
    op.create_index(
        "ix_finance_value_links_user_transaction",
        "finance_value_links",
        ["user_id", "transaction_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_finance_value_links_user_transaction", table_name="finance_value_links")
    op.drop_index("ix_finance_value_links_user_bill", table_name="finance_value_links")
    op.drop_table("finance_value_links")
