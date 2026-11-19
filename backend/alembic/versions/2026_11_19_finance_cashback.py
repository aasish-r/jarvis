"""Money: the cashback flag on a refund (#527)

Additive only. ``finance_transactions.cashback`` marks a card credit the bank's
own words prove is cashback, a reward redemption or a fee reversal. The row stays
a refund (it still lowers total Spent) but belongs to no Head. Existing rows
default to false; a one-time backfill flags the old ones from stored evidence.

Revision ID: 2026_11_19_finance_cashback
Revises: 2026_11_19_gmail_backfill_extend
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_finance_cashback"
down_revision: str | Sequence[str] | None = "2026_11_19_gmail_backfill_extend"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(
            sa.Column("cashback", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_column("cashback")
