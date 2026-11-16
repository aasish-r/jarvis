"""Money: when an account was archived (#354)

Additive only. ``finance_accounts.archived_at`` is the moment the owner archived
the account; the captured rows archiving took out of the totals carry the same
``deleted_at``, so restoring the account brings exactly those back.

Revision ID: 2026_11_16_finance_account_archived_at
Revises: 2026_11_16_finance_wallet_accounts
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_account_archived_at"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_wallet_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_accounts") as batch:
        batch.add_column(sa.Column("archived_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_column("archived_at")
